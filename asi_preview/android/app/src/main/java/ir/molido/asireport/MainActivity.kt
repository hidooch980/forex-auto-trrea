package ir.molido.asireport

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONObject

class MainActivity : Activity() {
    private lateinit var report: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            val padding = (24 * resources.displayMetrics.density).toInt()
            setPadding(padding, padding * 2, padding, padding)
        }
        panel.addView(TextView(this).apply { text = "گزارش آفلاین MGX + ASI"; textSize = 23f })
        panel.addView(Button(this).apply {
            text = "باز کردن فایل گزارش JSON"
            setOnClickListener {
                @Suppress("DEPRECATION")
                startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = "application/json"
                }, 1)
            }
        })
        report = TextView(this).apply {
            text = "فقط نمایش گزارش ساختگی؛ بدون اتصال، حساب یا سفارش."
            textSize = 17f
        }
        panel.addView(report)
        setContentView(ScrollView(this).apply { addView(panel) })
    }

    @Deprecated("Handles the platform document picker")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != 1 || resultCode != RESULT_OK) return
        val uri = data?.data ?: return
        report.text = runCatching {
            val source = contentResolver.openInputStream(uri) ?: error("Unreadable report")
            val bytes = source.use {
                val output = java.io.ByteArrayOutputStream()
                val block = ByteArray(4096)
                while (true) {
                    val count = it.read(block)
                    if (count < 0) break
                    require(output.size() + count <= 16 * 1024)
                    output.write(block, 0, count)
                }
                output.toByteArray()
            }
            val value = JSONObject(bytes.toString(Charsets.UTF_8))
            require(value.getString("schema") == "mgx-asi-offline-review-v1")
            require(value.get("synthetic") == true && value.get("execution_authorized") == false)
            require(value.getString("instrument") == "EURUSD")
            require(value.getString("council_status") == "CONFLICTED")
            require(value.get("journal_verified") == true && value.get("replay_rejected") == true)
            "نماد نمونه: EURUSD\nنظر بازبین‌ها: متفاوت\n" +
                "در گزارش: ثبت معتبر و درخواست تکراری رد شد\n" +
                "مجوز سفارش: ندارد\n\nنمایش فایل؛ اصالت آن مستقلاً بررسی نشده است."
        }.getOrElse { "این فایل، گزارش آزمایشی معتبر برای نمایش نیست." }
    }
}
