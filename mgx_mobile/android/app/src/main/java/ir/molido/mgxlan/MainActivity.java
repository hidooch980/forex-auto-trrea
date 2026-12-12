package ir.molido.mgxlan;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import com.google.zxing.integration.android.IntentIntegrator;
import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private final ExecutorService work = Executors.newSingleThreadExecutor();
    private final ArrayList<Button> buttons = new ArrayList<>();
    private SessionVault vault;
    private SessionVault.Session session;
    private LinearLayout body;
    private TextView status, report, device;
    private boolean busy;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.rgb(13, 22, 38));
        body = new LinearLayout(this);
        body.setPadding(dp(20), dp(28), dp(20), dp(28));
        body.setOrientation(LinearLayout.VERTICAL);
        body.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);
        scroll.addView(body);
        setContentView(scroll);
        if (android.os.Build.VERSION.SDK_INT >= 30) {
            scroll.setOnApplyWindowInsetsListener((view, insets) -> {
                android.graphics.Insets bars = insets.getInsets(android.view.WindowInsets.Type.systemBars());
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return insets;
            });
            scroll.requestApplyInsets();
        }
        label("MGX ASI  •  پیش‌نمایش شبکه خصوصی", 24);
        label("حساب آزمایشی، فقط خواندنی. اتصال مستقیم روی وای‌فای مشترک.", 15);
        status = label("در حال بررسی اتصال ذخیره‌شده…", 16);
        device = label("", 13);
        vault = new SessionVault(this);
        addButton("اسکن QR از صفحه ویندوز", this::scan);
        addButton("وارد کردن کد اتصال", this::enterCode);
        addButton("تازه‌سازی گزارش حساب", this::refresh);
        addButton("درخواست بررسی نسخه EA دمو", this::askQueue);
        addButton("فراموش کردن اتصال در این گوشی", this::askForget);
        report = label("", 16);
        run(() -> vault.load(), saved -> {
            session = saved;
            if (saved == null) {
                status.setText("هنوز دستگاهی متصل نیست.");
            } else {
                pairedLabel();
                refresh();
            }
        }, error -> status.setText("اتصال ذخیره‌شده قابل استفاده نیست. آن را فراموش کنید و دوباره وصل شوید."));
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private TextView label(String value, int size) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(Color.rgb(233, 239, 248));
        view.setPadding(0, dp(7), 0, dp(7));
        view.setTextDirection(View.TEXT_DIRECTION_FIRST_STRONG_RTL);
        body.addView(view);
        return view;
    }

    private void addButton(String text, Runnable click) {
        Button view = new Button(this);
        view.setText(text);
        view.setAllCaps(false);
        view.setOnClickListener(v -> click.run());
        body.addView(view);
        buttons.add(view);
    }

    private void scan() {
        IntentIntegrator scanner = new IntentIntegrator(this);
        scanner.setCaptureActivity(QrActivity.class);
        scanner.setDesiredBarcodeFormats(IntentIntegrator.QR_CODE);
        scanner.setBeepEnabled(false);
        scanner.setBarcodeImageEnabled(false);
        scanner.setOrientationLocked(true);
        scanner.setPrompt("QR را فقط از صفحه ویندوز خودتان اسکن کنید.");
        scanner.initiateScan();
    }

    @SuppressWarnings("deprecation")
    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != IntentIntegrator.REQUEST_CODE) return;
        var scanned = IntentIntegrator.parseActivityResult(requestCode, resultCode, data);
        if (scanned != null && scanned.getContents() != null) {
            offerPair(scanned.getContents());
        } else {
            status.setText("اسکن کامل نشد. اگر دوربین در دسترس نیست کد را دستی وارد کنید.");
        }
    }

    private void enterCode() {
        EditText code = new EditText(this);
        code.setSingleLine(true);
        code.setSaveEnabled(false);
        code.setTextDirection(View.TEXT_DIRECTION_LTR);
        code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        code.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(480)});
        code.setHint("mgx-pair://v1?…");
        new AlertDialog.Builder(this).setTitle("کد اتصال یک‌بارمصرف")
                .setMessage("کد را فقط از کامپیوتر خودتان بردارید و برای کسی نفرستید.")
                .setView(code).setNegativeButton("لغو", null)
                .setPositiveButton("بررسی کد", (d,w) -> {
                    String value = code.getText().toString().trim();
                    code.setText("");
                    offerPair(value);
                }).show();
    }

    private void offerPair(String raw) {
        final PairCode pair;
        try {
            pair = PairCode.parse(raw, System.currentTimeMillis() / 1000L);
        } catch (IllegalArgumentException ex) {
            status.setText("کد نامعتبر یا منقضی است. از ویندوز کد جدید بگیرید.");
            return;
        }
        new AlertDialog.Builder(this).setTitle("اتصال به کامپیوتر")
                .setMessage("فقط اگر این QR یا کد را همین حالا از ویندوز خودتان گرفتید، وصل شوید.\n\n"
                        + pair.endpoint.origin
                        + (session == null ? "" : "\n\nاتصال ذخیره‌شده در این گوشی جایگزین می‌شود."))
                .setNegativeButton("لغو", null)
                .setPositiveButton("اتصال", (d,w) -> pair(pair)).show();
    }

    private void pair(PairCode code) {
        if (code.expiration <= System.currentTimeMillis() / 1000L) {
            status.setText("کد منقضی شده. از ویندوز کد جدید بگیرید.");
            return;
        }
        status.setText("در حال تأیید هویت کامپیوتر…");
        run(() -> {
            JSONObject data = new JSONObject(LanClient.request(code.endpoint, LanClient.Action.PAIR, code.invite));
            SessionVault.Session paired = new SessionVault.Session(code.endpoint, data.getString("bearer"),
                    data.getString("device_id"), data.getLong("expires_utc_epoch"));
            vault.save(paired);
            return paired;
        }, paired -> {
            session = paired;
            report.setText("");
            pairedLabel();
            refresh();
        }, this::showFailure);
    }

    private void pairedLabel() {
        if (session == null) device.setText("");
        else device.setText("کامپیوتر: " + session.endpoint.host + "\nشناسه این گوشی: " + session.device);
    }

    private void refresh() {
        SessionVault.Session saved = session;
        if (saved == null) {
            status.setText("اول گوشی را با ویندوز جفت کنید.");
            return;
        }
        status.setText("در حال دریافت گزارش…");
        report.setText("");
        run(() -> formatReport(new JSONObject(LanClient.request(saved.endpoint,
                    LanClient.Action.REPORT, saved.bearer))),
                rendered -> {
                    status.setText("گزارش دریافت شد. معامله از گوشی فعال نیست.");
                    report.setText(rendered);
                }, this::showFailure);
    }

    private static String formatReport(JSONObject value) throws Exception {
        if (!"mgx-private-account-view-v1".equals(value.getString("schema"))
                || !"SYNTHETIC_FIXTURE".equals(value.getString("source"))
                || !Boolean.FALSE.equals(value.get("execution_allowed"))) {
            throw new IllegalArgumentException("Only a synthetic read-only report is accepted.");
        }
        String freshness = value.getString("freshness"), ccy = value.getString("currency");
        if (!(freshness.equals("STALE") || freshness.equals("FRESH")) || !ccy.matches("[A-Z]{3}")) {
            throw new IllegalArgumentException("Invalid report metadata.");
        }
        StringBuilder out = new StringBuilder("داده ساختگی برای تست\n")
                .append(freshness.equals("STALE") ? "داده قدیمی است" : "داده تازه است")
                .append(" • زمان UTC: ").append(value.getString("as_of_utc"))
                .append("\n\nموجودی: ").append(value.getDouble("balance")).append(" ").append(ccy)
                .append("\nارزش حساب: ").append(value.getDouble("equity")).append(" ").append(ccy)
                .append("\nمارجین مصرف‌شده: ").append(value.getDouble("used_margin"))
                .append("\nمارجین آزاد: ").append(value.getDouble("free_margin"))
                .append("\nریسک گزارش‌شده: ").append(value.getDouble("risk_used"))
                .append("\n\nمعاملات باز");
        rows(out, value.getJSONArray("open_positions"), false);
        out.append("\n\nتاریخچه اخیر");
        rows(out, value.getJSONArray("recent_closed"), true);
        return out.toString();
    }

    private static void rows(StringBuilder out, JSONArray values, boolean closed) throws Exception {
        int count = values.length();
        if (count > (closed ? 100 : 50)) throw new IllegalArgumentException("Too many rows.");
        if (count == 0) out.append("\nموردی نیست.");
        for (int i = 0; i < count; i++) {
            JSONObject row = values.getJSONObject(i);
            String symbol = row.getString("symbol"), side = row.getString("side");
            if (!symbol.matches("[A-Za-z0-9][A-Za-z0-9._-]{0,29}")
                    || !(side.equals("BUY") || side.equals("SELL"))) {
                throw new IllegalArgumentException("Invalid position.");
            }
            double pnl = row.getDouble(closed ? "realized_pnl" : "unrealized_pnl");
            out.append("\n").append(symbol).append(" • ").append(side.equals("BUY") ? "خرید" : "فروش")
                    .append(" • حجم ").append(row.getDouble("volume")).append(" • سود/زیان ").append(pnl);
            if (closed) out.append(" • ").append(row.getString("closed_utc"));
        }
    }

    private void askQueue() {
        if (session == null) {
            status.setText("اول گوشی را با ویندوز جفت کنید.");
            return;
        }
        new AlertDialog.Builder(this).setTitle("صف بررسی EA دمو")
                .setMessage("این کار فقط درخواست بررسی نسخهٔ آزمایشی را ثبت می‌کند. هیچ EA نصب یا عوض نمی‌شود.")
                .setNegativeButton("لغو", null)
                .setPositiveButton("ثبت درخواست", (d,w) -> queue()).show();
    }

    private void queue() {
        SessionVault.Session saved = session;
        if (saved == null) return;
        status.setText("در حال ثبت درخواست دمو…");
        run(() -> {
            JSONObject value = new JSONObject(LanClient.request(saved.endpoint,
                    LanClient.Action.DEMO_QUEUE, saved.bearer));
            String state = value.getString("state");
            if (!Boolean.FALSE.equals(value.get("execution_allowed"))
                    || !(state.equals("QUEUED_DEMO") || state.equals("ALREADY_QUEUED"))) {
                throw new IllegalArgumentException("Invalid request state.");
            }
            if (state.equals("ALREADY_QUEUED")) return "قبلاً یک درخواست دمو در صف است. چیزی نصب نشده.";
            String id = value.getString("request_id");
            if (!PairCode.DEVICE.matcher(id).matches()) throw new IllegalArgumentException("Invalid ticket.");
            return "در صف ثبت شد؛ چیزی نصب نشده.\nکد درخواست: " + id;
        }, summary -> status.setText(summary), ex -> {
            if (ex instanceof LanClient.Denied && ((LanClient.Denied) ex).code == 403)
                status.setText("اجازهٔ درخواست دمو داده نشده یا اتصال منقضی شده. در ویندوز بررسی کنید.");
            else showFailure(ex);
        });
    }

    private void askForget() {
        new AlertDialog.Builder(this).setTitle("حذف اتصال از گوشی")
                .setMessage("برای لغو دسترسی این گوشی از سمت سرویس، دستگاه را در ویندوز هم لغو کنید.")
                .setNegativeButton("لغو", null)
                .setPositiveButton("حذف از گوشی", (d,w) -> run(() -> {
                    vault.clear();
                    return true;
                }, result -> {
                    session = null;
                    pairedLabel();
                    report.setText("");
                    status.setText("اتصال از این گوشی پاک شد.");
                }, this::showFailure)).show();
    }

    private void showFailure(Exception error) {
        if (error instanceof javax.net.ssl.SSLException)
            status.setText("هویت کامپیوتر تأیید نشد. کد را مستقیم از ویندوز خودتان بگیرید.");
        else if (error instanceof LanClient.Denied && ((LanClient.Denied) error).code == 403)
            status.setText("کد یا دسترسی پذیرفته نشد. یک کد تازه بگیرید.");
        else if (error instanceof LanClient.Denied && ((LanClient.Denied) error).code == 503)
            status.setText("گزارش این حساب فعلاً در دسترس نیست.");
        else status.setText("ارتباط کامل نشد. وای‌فای مشترک و روشن بودن سرویس ویندوز را بررسی کنید.");
    }

    private interface Result<T> { void accept(T value); }

    private <T> void run(Callable<T> action, Result<T> ok, Result<Exception> fail) {
        if (busy) return;
        setBusy(true);
        work.execute(() -> {
            try {
                T value = action.call();
                runOnUiThread(() -> finishWork(() -> ok.accept(value)));
            } catch (Exception error) {
                runOnUiThread(() -> finishWork(() -> fail.accept(error)));
            }
        });
    }

    private void setBusy(boolean state) {
        busy = state;
        for (Button button : buttons) button.setEnabled(!state);
    }

    private void finishWork(Runnable callback) {
        if (!isFinishing() && !isDestroyed()) {
            setBusy(false);
            callback.run();
        }
    }

    @Override protected void onDestroy() {
        work.shutdownNow();
        super.onDestroy();
    }
}
