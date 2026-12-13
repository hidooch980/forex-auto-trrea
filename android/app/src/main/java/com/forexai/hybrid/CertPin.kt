package com.molido.mgxmobile

import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.X509TrustManager

/** Exact leaf-certificate pinning: SHA-256 of the DER certificate must equal the QR `fp`. */
object CertPin {
    fun sha256Hex(der: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(der).joinToString("") { "%02x".format(it) }

    fun matches(der: ByteArray, expectedFp: String): Boolean {
        val actual = sha256Hex(der)
        return MessageDigest.isEqual(actual.toByteArray(), expectedFp.lowercase().toByteArray())
    }
}

/** Trusts exactly one certificate (the pinned one); the system CA store is never consulted. */
class PinnedTrustManager(private val expectedFp: String) : X509TrustManager {
    override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) =
        throw CertificateException("client_auth_not_supported")

    override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        val leaf = chain?.firstOrNull() ?: throw CertificateException("no_server_certificate")
        if (!CertPin.matches(leaf.encoded, expectedFp)) throw CertificateException("certificate_pin_mismatch")
        leaf.checkValidity()
    }

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
}
