package com.molido.mgxmobile

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.platform.LocalContext

private val MgxBackground = Color(0xFF080D18)
private val MgxSurface = Color(0xFF111B2B)
private val MgxAccent = Color(0xFF35D6B0)
private val MgxMuted = Color(0xFF9BAAC0)

private data class MobileSection(val title: String, val marker: String)

private val sections = listOf(
    MobileSection("خانه", "⌂"),
    MobileSection("حساب‌ها", "◎"),
    MobileSection("بازار", "◈"),
    MobileSection("شوراها", "◇"),
    MobileSection("ریسک", "△"),
    MobileSection("گزارش‌ها", "▤")
)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { MgxMobileApp() }
    }
}

@Composable
private fun MgxMobileApp() {
    var selected by remember { mutableIntStateOf(0) }
    var updateStatus by remember { mutableStateOf("به‌روزرسانی خودکار پس از انتشار کلید عمومی فعال می‌شود.") }
    val activity = LocalContext.current as ComponentActivity
    LaunchedEffect(Unit) {
        if (BuildConfig.MGX_UPDATE_PUBLIC_KEY_PEM.isNotBlank()) {
            UpdateManager.checkAndInstall(activity) { message ->
                activity.runOnUiThread { updateStatus = message }
            }
        }
    }
    MaterialTheme(colorScheme = darkColorScheme(
        primary = MgxAccent,
        background = MgxBackground,
        surface = MgxSurface,
        onBackground = Color.White,
        onSurface = Color.White
    )) {
        Scaffold(
            containerColor = MgxBackground,
            topBar = {
                Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp)) {
                    Text("MGX", color = MgxAccent, fontSize = 13.sp, fontWeight = FontWeight.Bold)
                    Text("مرکز کنترل همراه", color = Color.White, fontSize = 23.sp, fontWeight = FontWeight.Bold)
                    Text("یک هسته مرکزی • یکپارچه با Meta_MGX_5", color = MgxMuted, fontSize = 11.sp)
                    Text("نسخه ${BuildConfig.VERSION_NAME}  |  قرارداد MGX ${BuildConfig.MGX_CONTRACT_VERSION}", color = MgxMuted, fontSize = 10.sp)
                    Button(
                        enabled = BuildConfig.MGX_UPDATE_PUBLIC_KEY_PEM.isNotBlank(),
                        onClick = {
                            UpdateManager.checkAndInstall(activity) { message ->
                                activity.runOnUiThread { updateStatus = message }
                            }
                        }
                    ) { Text("بررسی و نصب به‌روزرسانی") }
                    Text(updateStatus, color = MgxMuted, fontSize = 10.sp)
                }
            },
            bottomBar = {
                NavigationBar(containerColor = MgxSurface) {
                    sections.forEachIndexed { index, section ->
                        NavigationBarItem(
                            selected = selected == index,
                            onClick = { selected = index },
                            icon = { Text(section.marker, fontSize = 17.sp) },
                            label = { Text(section.title, fontSize = 10.sp) }
                        )
                    }
                }
            }
        ) { padding ->
            Surface(Modifier.fillMaxSize().padding(padding), color = MgxBackground) {
                SectionContent(selected)
            }
        }
    }
}

@Composable
private fun SectionContent(index: Int) {
    LazyColumn(
        modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        item {
            StatusCard()
        }
        when (index) {
            0 -> {
                item { InfoCard("هسته مرکزی MGX", "وضعیت: متصل نیست", "تا زمان راه‌اندازی Gateway امن، داده زنده‌ای دریافت نمی‌شود.") }
                item { InfoCard("تصمیم‌گیری و شوراها", "در انتظار داده معتبر", "خروجی ایجنت‌ها و شوراها فقط پس از دریافت شواهد معتبر نمایش داده می‌شود.") }
                item { InfoCard("مجوز معاملات", "قفل‌شده", "این نسخه موبایل سفارش معاملاتی ارسال نمی‌کند.") }
            }
            1 -> item { InfoCard("حساب‌ها و بروکرها", "هنوز متصل نشده", "فهرست حساب‌ها پس از اتصال امن به MGX Core نمایش داده خواهد شد.") }
            2 -> item { InfoCard("بازار و تحلیل", "داده‌ای دریافت نشده", "قیمت، کندل و تحلیل بدون منبع و زمان دریافت نمایش داده نخواهد شد.") }
            3 -> item { InfoCard("ایجنت‌ها و شوراها", "در انتظار MGX Core", "موبایل هسته تصمیم‌گیری جداگانه ندارد؛ فقط نتایج هسته مرکزی را مشاهده می‌کند.") }
            4 -> item { InfoCard("ریسک و Drawdown", "در انتظار داده حساب", "هیچ حد ریسک یا وضعیت حسابی به‌صورت ساختگی نمایش داده نمی‌شود.") }
            else -> item { InfoCard("گزارش‌ها و شواهد", "هنوز گزارشی دریافت نشده", "گزارش‌ها پس از اتصال و دریافت سوابق امضاشده/قابل‌اعتبارسنجی در دسترس خواهند بود.") }
        }
        item { Spacer(Modifier.height(12.dp)) }
    }
}

@Composable
private fun StatusCard() {
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(20.dp),
        colors = CardDefaults.cardColors(containerColor = MgxSurface)
    ) {
        Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("●", color = Color(0xFFFFB454))
                Text("آفلاین / بدون اتصال Gateway", color = Color(0xFFFFD18A), fontWeight = FontWeight.SemiBold)
            }
            Text("هیچ داده زنده‌ای در دسترس نیست", color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Bold)
            Text("این وضعیت به معنی خطا یا قطعی بروکر نیست؛ هنوز مسیر امن اتصال MGX پیاده‌سازی نشده است.", color = MgxMuted, fontSize = 12.sp)
        }
    }
}

@Composable
private fun InfoCard(title: String, status: String, detail: String) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(18.dp),
        colors = CardDefaults.cardColors(containerColor = MgxSurface)
    ) {
        Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            Text(title, color = MgxAccent, fontSize = 13.sp, fontWeight = FontWeight.Bold)
            Text(status, color = Color.White, fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
            Text(detail, color = MgxMuted, fontSize = 12.sp)
        }
    }
}
