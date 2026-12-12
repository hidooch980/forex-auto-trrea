package com.molido.mgxmobile

import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.provider.Settings
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.KeyFactory
import java.security.Signature
import java.security.spec.X509EncodedKeySpec
import java.security.MessageDigest
import java.util.Base64
import java.util.concurrent.atomic.AtomicBoolean
import org.json.JSONObject

internal data class MobileUpdate(
    val versionName: String,
    val versionCode: Long,
    val contractVersion: String,
    val artifactUrl: String,
    val sha256: String
)

internal object UpdateManager {
    private const val MANIFEST_URL =
        "https://github.com/hidooch980/forex-auto-trrea/releases/latest/download/mobile-stable.json"
    private val MANIFEST_HOSTS = setOf("github.com", "release-assets.githubusercontent.com")
    private val ARTIFACT_HOSTS = setOf("github.com", "release-assets.githubusercontent.com")
    private const val MAX_MANIFEST_BYTES = 64 * 1024
    private const val MAX_APK_BYTES = 200L * 1024L * 1024L
    private val updateCheckRunning = AtomicBoolean(false)
    private val installPending = AtomicBoolean(false)

    fun checkAndInstall(context: Context, onStatus: (String) -> Unit) {
        if (installPending.get() || !updateCheckRunning.compareAndSet(false, true)) return
        Thread {
            try {
                onStatus("در حال بررسی نسخه رسمی…")
                val update = fetchUpdate(context)
                if (update == null) {
                    onStatus("نسخه فعلی به‌روز است.")
                    return@Thread
                }
                onStatus("نسخه ${update.versionName} پیدا شد؛ در حال دریافت…")
                val apk = download(update, context.cacheDir)
                onStatus("دانلود و کنترل SHA-256 موفق بود؛ آماده نصب…")
                requestInstall(context, apk, onStatus)
            } catch (error: Exception) {
                onStatus("به‌روزرسانی متوقف شد: ${error.message ?: "خطای نامشخص"}")
            } finally {
                updateCheckRunning.set(false)
            }
        }.start()
    }

    internal fun onInstallFinished() {
        installPending.set(false)
    }

    private fun fetchUpdate(context: Context): MobileUpdate? {
        // Gradle BuildConfig string literals may carry escaped newline sequences.
        // Normalize them before parsing the pinned PEM public key.
        val pem = BuildConfig.MGX_UPDATE_PUBLIC_KEY_PEM.replace("\\n", "\n").trim()
        require(pem.isNotBlank()) { "کلید عمومی به‌روزرسانی هنوز در Build تنظیم نشده است." }
        val connection = openHttps(MANIFEST_URL, MANIFEST_HOSTS)
        try {
            require(connection.responseCode == 200) { "دریافت فهرست نسخه‌ها ناموفق بود." }
            val bytes = connection.inputStream.use { input ->
                val output = java.io.ByteArrayOutputStream()
                val buffer = ByteArray(4096)
                var total = 0
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    total += count
                    require(total <= MAX_MANIFEST_BYTES) { "فایل اطلاعات نسخه بیش از حد بزرگ است." }
                    output.write(buffer, 0, count)
                }
                output.toByteArray()
            }
            val json = JSONObject(bytes.toString(Charsets.UTF_8))
            verifyManifest(json, pem)
            val expectedFields = setOf(
                "schema_version", "product", "application_id", "channel",
                "version_name", "version_code", "minimum_version_code",
                "contract_version", "artifact_url", "artifact_sha256",
                "signature_algorithm", "signature"
            )
            val actualFields = mutableSetOf<String>()
            val fieldIterator = json.keys()
            while (fieldIterator.hasNext()) actualFields.add(fieldIterator.next())
            require(actualFields == expectedFields && json.getInt("schema_version") == 1) {
                "ساختار manifest پشتیبانی نمی‌شود."
            }
            require(json.getString("product") == "MGX_MOBILE") { "محصول در manifest معتبر نیست." }
            require(json.getString("application_id") == context.packageName) { "شناسه برنامه مطابقت ندارد." }
            require(json.getString("channel") == "stable") { "کانال انتشار معتبر نیست." }
            val packageInfo = context.packageManager.getPackageInfo(context.packageName, 0)
            val currentCode = if (Build.VERSION.SDK_INT >= 28) packageInfo.longVersionCode else packageInfo.versionCode.toLong()
            val newCode = json.getLong("version_code")
            val minimumCode = json.getLong("minimum_version_code")
            require(newCode > 0 && minimumCode > 0 && minimumCode <= newCode) { "versionCode نامعتبر است." }
            require(Regex("^(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)$").matches(json.getString("version_name"))) {
                "نسخه نرم‌افزار باید از الگوی MAJOR.MINOR.PATCH پیروی کند."
            }
            if (newCode <= currentCode) return null
            require(minimumCode <= currentCode) {
                "این نسخه نیازمند بازیابی دستی از نسخه جدیدتر است."
            }
            require(json.getString("contract_version") == BuildConfig.MGX_CONTRACT_VERSION) {
                "نسخه جدید با قرارداد MGX نصب‌شده سازگار نیست."
            }
            val artifact = json.getString("artifact_url")
            validateHttps(artifact, ARTIFACT_HOSTS)
            val digest = json.getString("artifact_sha256")
            require(Regex("^[0-9a-f]{64}$").matches(digest)) { "SHA-256 نسخه نامعتبر است." }
            return MobileUpdate(
                json.getString("version_name"), newCode,
                json.getString("contract_version"), artifact, digest
            )
        } finally {
            connection.disconnect()
        }
    }

    private fun verifyManifest(json: JSONObject, pem: String) {
        require(json.getString("signature_algorithm") == "SHA256withRSA") {
            "الگوریتم امضای manifest پشتیبانی نمی‌شود."
        }
        val signatureText = json.getString("signature")
        val keys = mutableListOf<String>()
        val iterator = json.keys()
        while (iterator.hasNext()) {
            val key = iterator.next()
            if (key != "signature") keys.add(key)
        }
        keys.sort()
        val canonical = keys.joinToString(prefix = "{", postfix = "}") { key ->
            val value = json.get(key)
            val encoded = when (value) {
                is String -> JSONObject.quote(value)
                is Number, is Boolean -> value.toString()
                else -> throw IllegalArgumentException("نوع داده manifest پشتیبانی نمی‌شود.")
            }
            "${JSONObject.quote(key)}:$encoded"
        }
        val encodedKey = pem
            .replace("-----BEGIN PUBLIC KEY-----", "")
            .replace("-----END PUBLIC KEY-----", "")
            .replace(Regex("\\s"), "")
        val keyBytes = Base64.getDecoder().decode(encodedKey)
        val publicKey = KeyFactory.getInstance("RSA")
            .generatePublic(X509EncodedKeySpec(keyBytes))
        require((publicKey as java.security.interfaces.RSAPublicKey).modulus.bitLength() >= 3072) {
            "کلید عمومی به‌روزرسانی باید حداقل RSA-3072 باشد."
        }
        val verifier = Signature.getInstance("SHA256withRSA")
        verifier.initVerify(publicKey)
        verifier.update(canonical.toByteArray(Charsets.UTF_8))
        require(verifier.verify(Base64.getDecoder().decode(signatureText))) {
            "امضای دیجیتال manifest معتبر نیست."
        }
    }

    private fun download(update: MobileUpdate, cacheDir: File): File {
        val connection = openHttps(update.artifactUrl, ARTIFACT_HOSTS)
        val temporary = File(cacheDir, "mgx-mobile-update.apk.part")
        val target = File(cacheDir, "mgx-mobile-update.apk")
        try {
            require(connection.responseCode == 200) { "دریافت APK ناموفق بود." }
            val digest = MessageDigest.getInstance("SHA-256")
            var total = 0L
            connection.inputStream.use { input ->
                temporary.outputStream().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        total += count
                        require(total <= MAX_APK_BYTES) { "حجم APK بیش از حد مجاز است." }
                        digest.update(buffer, 0, count)
                        output.write(buffer, 0, count)
                    }
                    output.fd.sync()
                }
            }
            val actual = digest.digest().joinToString("") { "%02x".format(it) }
            require(total > 0 && actual == update.sha256) { "کنترل SHA-256 فایل APK ناموفق بود." }
            if (target.exists()) target.delete()
            require(temporary.renameTo(target)) { "ذخیره APK تأییدشده ناموفق بود." }
            return target
        } catch (error: Exception) {
            temporary.delete()
            throw error
        } finally {
            connection.disconnect()
        }
    }

    private fun requestInstall(context: Context, apk: File, onStatus: (String) -> Unit) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
            !context.packageManager.canRequestPackageInstalls()
        ) {
            onStatus("برای نصب نسخه جدید، اجازه نصب برنامه از این منبع را در تنظیمات فعال کنید.")
            val settings = Intent(
                Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:${context.packageName}")
            ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(settings)
            return
        }
        if (!installPending.compareAndSet(false, true)) {
            onStatus("درخواست نصب قبلی هنوز تعیین تکلیف نشده است.")
            return
        }
        var installer: PackageInstaller? = null
        var sessionId: Int? = null
        try {
            installer = context.packageManager.packageInstaller
            val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
            val createdSessionId = installer.createSession(params)
            sessionId = createdSessionId
            installer.openSession(createdSessionId).use { session ->
                apk.inputStream().use { input ->
                    session.openWrite("mgx-mobile.apk", 0, apk.length()).use { output ->
                        input.copyTo(output)
                        session.fsync(output)
                    }
                }
                val callback = Intent(context, UpdateInstallReceiver::class.java)
                val pending = android.app.PendingIntent.getBroadcast(
                    context, createdSessionId, callback,
                    android.app.PendingIntent.FLAG_UPDATE_CURRENT or
                        (if (Build.VERSION.SDK_INT >= 31) android.app.PendingIntent.FLAG_MUTABLE else 0)
                )
                session.commit(pending.intentSender)
                sessionId = null
            }
            onStatus("درخواست نصب به Android ارسال شد؛ تأیید نهایی نصب با کاربر است.")
        } catch (error: Exception) {
            sessionId?.let { id -> runCatching { installer?.abandonSession(id) } }
            installPending.set(false)
            throw error
        }
    }

    private fun openHttps(url: String, allowedHosts: Set<String>): HttpURLConnection {
        validateHttps(url, allowedHosts)
        var current = URL(url)
        repeat(4) { attempt ->
            // Use Android's default URLConnection/ProxySelector so system VPN,
            // private DNS and proxy routing remain user-controlled. Never inspect
            // public IP geolocation or add VPN/country-based access checks here.
            val connection = (current.openConnection() as HttpURLConnection).apply {
                instanceFollowRedirects = false
                connectTimeout = 15000
                readTimeout = 30000
            }
            val code = try {
                connection.responseCode
            } catch (error: Exception) {
                connection.disconnect()
                throw error
            }
            if (code in 300..399) {
                val location = connection.getHeaderField("Location")
                connection.disconnect()
                require(attempt < 3 && !location.isNullOrBlank()) {
                    "زنجیره تغییر مسیر به‌روزرسانی نامعتبر است."
                }
                current = URL(current, location)
                validateHttps(current.toString(), allowedHosts)
            } else {
                if (code != 200) {
                    connection.disconnect()
                    throw IllegalStateException("دریافت منبع به‌روزرسانی ناموفق بود.")
                }
                try {
                    validateHttps(connection.url.toString(), allowedHosts)
                } catch (error: Exception) {
                    connection.disconnect()
                    throw error
                }
                return connection
            }
        }
        throw IllegalStateException("تعداد تغییر مسیرهای به‌روزرسانی بیش از حد مجاز است.")
    }

    private fun validateHttps(value: String, hosts: Set<String>) {
        val parsed = Uri.parse(value)
        require(parsed.scheme == "https" && parsed.host in hosts &&
            parsed.port in listOf(-1, 443) && parsed.userInfo == null && parsed.fragment == null
        ) { "نشانی به‌روزرسانی خارج از فهرست امن است." }
    }
}

class UpdateInstallReceiver : android.content.BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            val confirmation = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)
            if (confirmation != null) {
                confirmation.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                context.startActivity(confirmation)
            } else {
                UpdateManager.onInstallFinished()
            }
        } else {
            UpdateManager.onInstallFinished()
        }
    }
}
