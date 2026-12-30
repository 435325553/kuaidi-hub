package com.kuaidi.hub;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.text.InputType;
import android.text.TextUtils;
import android.util.Base64;
import android.view.ViewGroup;
import android.view.Window;
import android.webkit.JavascriptInterface;
import android.webkit.JsPromptResult;
import android.webkit.JsResult;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;

/**
 * 快递管家 Android 客户端：原生 WebView 壳，加载 NAS 上的网页端。
 * 补强了：blob 导出保存到「下载」、剪贴板桥接、confirm/alert 原生弹窗、断网改地址页。
 */
public class MainActivity extends Activity {
    private static final String DEFAULT_URL = "http://192.168.1.100:8099";
    private static final String PREFS = "kuaidi_hub";
    private static final String KEY_URL = "server_url";
    private static final int REQ_FILE = 1001;
    private static final int REQ_PERM = 1002;

    private WebView webView;
    private SharedPreferences prefs;
    private ValueCallback<Uri[]> fileCallback;
    private String pendingName, pendingMime, pendingB64;
    private long lastBackAt = 0L;
    private boolean showingError = false;

    /** 页面加载后注入：拦截 blob 下载 + 剪贴板 polyfill（HTTP 下 navigator.clipboard 不可用） */
    private static final String HOOK_JS =
            "(function(){try{" +
            "if(!window.__kdHook){window.__kdHook=1;" +
            "var oc=URL.createObjectURL,blobs={};" +
            "URL.createObjectURL=function(b){var u=oc.call(URL,b);try{blobs[u]=b;}catch(e){}return u;};" +
            "var ock=HTMLAnchorElement.prototype.click;" +
            "HTMLAnchorElement.prototype.click=function(){" +
            "try{var href=this.href,name=this.download||'';" +
            "if(href&&href.indexOf('blob:')===0&&name&&blobs[href]&&window.KuaidiAndroid){" +
            "var b=blobs[href],fr=new FileReader();" +
            "fr.onload=function(){var s=String(fr.result),i=s.indexOf(','),mime='application/octet-stream';" +
            "var m=s.match(/^data:([^;,]+)/);if(m)mime=m[1];" +
            "window.KuaidiAndroid.saveBase64(name,mime,s.slice(i+1));};" +
            "fr.readAsDataURL(b);return;}}catch(e){}" +
            "return ock.apply(this,arguments);};" +
            "}" +
            "if(!navigator.clipboard||!navigator.clipboard.writeText){" +
            "try{Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:function(t){" +
            "return new Promise(function(res,rej){try{window.KuaidiAndroid.copy(String(t));res();}catch(e){rej(e);}});" +
            "}}});}catch(e){}" +
            "}" +
            "}catch(e){}})();";

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);

        FrameLayout root = new FrameLayout(this);
        root.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.setBackgroundColor(0xFFF4F5F8);

        webView = new WebView(this);
        webView.setLayoutParams(new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        webView.setBackgroundColor(0xFFF4F5F8);
        root.addView(webView);
        setContentView(root);

        WebSettings s = webView.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        s.setUserAgentString(s.getUserAgentString() + " KuaidiHubApp/1.0");
        if (Build.VERSION.SDK_INT >= 33) {
            s.setAlgorithmicDarkeningAllowed(false);
        }

        webView.addJavascriptInterface(new Bridge(), "KuaidiAndroid");
        webView.setWebViewClient(new Client());
        webView.setWebChromeClient(new Chrome());
        webView.setDownloadListener((url, userAgent, contentDisposition, mimetype, contentLength) -> {
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
            } catch (Exception e) {
                toastInternal("无法打开下载链接");
            }
        });

        loadServer();
    }

    /** 先探测 /health，可达再交给 WebView；不可达直接显示错误页（避免前端从缓存加载后卡在「加载中」） */
    private void loadServer() {
        final String url = serverUrl();
        new Thread(() -> {
            final boolean ok = probe(url + "/health");
            runOnUiThread(() -> {
                if (isFinishing() || isDestroyed()) return;
                if (ok) {
                    showingError = false;
                    webView.loadUrl(url);
                } else {
                    showErrorPage(url);
                }
            });
        }).start();
    }

    private boolean probe(String healthUrl) {
        java.net.HttpURLConnection c = null;
        try {
            c = (java.net.HttpURLConnection) new java.net.URL(healthUrl).openConnection();
            c.setConnectTimeout(2500);
            c.setReadTimeout(2500);
            c.setRequestMethod("GET");
            int code = c.getResponseCode();
            return code > 0 && code < 500;
        } catch (Exception e) {
            return false;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    // ---------- WebView 客户端 ----------

    private class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            String scheme = uri.getScheme() == null ? "" : uri.getScheme();
            if ("http".equals(scheme) || "https".equals(scheme)) {
                if (isSameServer(uri)) return false;
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, uri));
                } catch (Exception e) {
                    toastInternal("无法打开链接");
                }
                return true;
            }
            if ("javascript".equals(scheme) || "about".equals(scheme)
                    || "data".equals(scheme) || "blob".equals(scheme)) {
                return false;
            }
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, uri));
            } catch (Exception ignored) {
            }
            return true;
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            super.onPageFinished(view, url);
            if (url != null && (url.startsWith("http://") || url.startsWith("https://"))) {
                showingError = false;
                view.evaluateJavascript(HOOK_JS, null);
            }
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request != null && request.isForMainFrame()) {
                showErrorPage(serverUrl());
            }
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse errorResponse) {
            if (request != null && request.isForMainFrame() && errorResponse != null
                    && errorResponse.getStatusCode() >= 500) {
                showErrorPage(serverUrl());
            }
        }
    }

    private class Chrome extends WebChromeClient {
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            if (fileCallback != null) fileCallback.onReceiveValue(null);
            fileCallback = callback;
            try {
                Intent intent = params.createIntent();
                if (intent == null) {
                    intent = new Intent(Intent.ACTION_GET_CONTENT);
                    intent.setType("*/*");
                    intent.addCategory(Intent.CATEGORY_OPENABLE);
                }
                startActivityForResult(Intent.createChooser(intent, "选择文件"), REQ_FILE);
                return true;
            } catch (Exception e) {
                fileCallback = null;
                return false;
            }
        }

        @Override
        public boolean onJsAlert(WebView view, String url, String message, final JsResult result) {
            new AlertDialog.Builder(MainActivity.this)
                    .setTitle("提示")
                    .setMessage(message)
                    .setPositiveButton("确定", (d, w) -> result.confirm())
                    .setOnCancelListener(d -> result.cancel())
                    .show();
            return true;
        }

        @Override
        public boolean onJsConfirm(WebView view, String url, String message, final JsResult result) {
            new AlertDialog.Builder(MainActivity.this)
                    .setTitle("请确认")
                    .setMessage(message)
                    .setPositiveButton("确定", (d, w) -> result.confirm())
                    .setNegativeButton("取消", (d, w) -> result.cancel())
                    .setOnCancelListener(d -> result.cancel())
                    .show();
            return true;
        }

        @Override
        public boolean onJsPrompt(WebView view, String url, String message, String defaultValue,
                                  final JsPromptResult result) {
            final EditText et = new EditText(MainActivity.this);
            et.setInputType(InputType.TYPE_CLASS_TEXT);
            et.setText(defaultValue == null ? "" : defaultValue);
            new AlertDialog.Builder(MainActivity.this)
                    .setTitle(message)
                    .setView(et)
                    .setPositiveButton("确定", (d, w) -> result.confirm(et.getText().toString()))
                    .setNegativeButton("取消", (d, w) -> result.cancel())
                    .setOnCancelListener(d -> result.cancel())
                    .show();
            return true;
        }
    }

    // ---------- JS 桥 ----------

    private class Bridge {
        @JavascriptInterface
        public void reload() {
            runOnUiThread(() -> {
                showingError = false;
                loadServer();
            });
        }

        @JavascriptInterface
        public void setServerUrl(String url) {
            String u = normalizeUrl(url);
            if (u != null) prefs.edit().putString(KEY_URL, u).apply();
            runOnUiThread(() -> {
                showingError = false;
                loadServer();
            });
        }

        @JavascriptInterface
        public String getServerUrl() {
            return serverUrl();
        }

        @JavascriptInterface
        public void copy(final String text) {
            runOnUiThread(() -> {
                try {
                    ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                    cm.setPrimaryClip(ClipData.newPlainText("kuaidi", text == null ? "" : text));
                    toastInternal("已复制");
                } catch (Exception ignored) {
                }
            });
        }

        @JavascriptInterface
        public void toast(final String msg) {
            runOnUiThread(() -> toastInternal(msg));
        }

        @JavascriptInterface
        public void saveBase64(final String name, final String mime, final String base64) {
            runOnUiThread(() -> doSave(name, mime, base64));
        }
    }

    // ---------- 文件保存（导出 Excel 等） ----------

    private void doSave(String name, String mime, String base64) {
        try {
            byte[] data = Base64.decode(base64, Base64.DEFAULT);
            String safe = sanitizeName(name);
            if (TextUtils.isEmpty(mime)) mime = "application/octet-stream";
            if (Build.VERSION.SDK_INT >= 29) {
                ContentValues cv = new ContentValues();
                cv.put(MediaStore.Downloads.DISPLAY_NAME, safe);
                cv.put(MediaStore.Downloads.MIME_TYPE, mime);
                cv.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/快递管家");
                cv.put(MediaStore.Downloads.IS_PENDING, 1);
                Uri uri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
                if (uri == null) throw new IllegalStateException("无法创建下载文件");
                try (OutputStream os = getContentResolver().openOutputStream(uri)) {
                    if (os == null) throw new IllegalStateException("无法写入下载文件");
                    os.write(data);
                    os.flush();
                }
                ContentValues done = new ContentValues();
                done.put(MediaStore.Downloads.IS_PENDING, 0);
                getContentResolver().update(uri, done, null, null);
                toastInternal("已保存到 下载/快递管家/" + safe);
            } else {
                if (checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                        != PackageManager.PERMISSION_GRANTED) {
                    pendingName = name;
                    pendingMime = mime;
                    pendingB64 = base64;
                    requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE}, REQ_PERM);
                    return;
                }
                File dir = new File(Environment.getExternalStoragePublicDirectory(
                        Environment.DIRECTORY_DOWNLOADS), "快递管家");
                if (!dir.exists() && !dir.mkdirs()) throw new IllegalStateException("无法创建目录");
                File out = new File(dir, safe);
                try (FileOutputStream fos = new FileOutputStream(out)) {
                    fos.write(data);
                }
                toastInternal("已保存到 " + out.getAbsolutePath());
            }
        } catch (Exception e) {
            toastInternal("保存失败：" + e.getMessage());
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_PERM) {
            if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED
                    && pendingB64 != null) {
                String n = pendingName, m = pendingMime, b = pendingB64;
                pendingName = pendingMime = pendingB64 = null;
                doSave(n, m, b);
            } else {
                pendingName = pendingMime = pendingB64 = null;
                toastInternal("需要存储权限才能保存文件");
            }
        }
    }

    private String sanitizeName(String name) {
        if (name == null) name = "";
        name = name.replaceAll("[\\\\/:*?\"<>|\\x00-\\x1f]", "_").trim();
        if (name.isEmpty()) name = "download_" + System.currentTimeMillis();
        return name;
    }

    // ---------- 错误页 ----------

    private void showErrorPage(String url) {
        showingError = true;
        String safe = TextUtils.htmlEncode(url == null ? "" : url);
        String html = "<!doctype html><html><head><meta charset='utf-8'>"
                + "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                + "<style>body{margin:0;background:#f4f5f8;font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;"
                + "color:#111827;display:flex;align-items:center;justify-content:center;min-height:100vh}"
                + ".box{padding:24px;width:100%;max-width:360px;text-align:center}"
                + ".ico{font-size:44px}.t{font-size:18px;font-weight:700;margin-top:12px}"
                + ".s{font-size:13px;color:#6b7280;margin-top:8px;line-height:1.6}"
                + ".u{font-size:12px;color:#9ca3af;margin-top:6px;word-break:break-all}"
                + "input{box-sizing:border-box;width:100%;margin-top:18px;padding:11px 12px;border:1px solid #d1d5db;"
                + "border-radius:10px;font-size:14px;text-align:center;outline:none;background:#fff;color:#111827}"
                + "button{width:100%;margin-top:10px;padding:13px;border:0;border-radius:10px;font-size:15px;"
                + "font-weight:700;background:#ff6a00;color:#fff}"
                + ".b2{background:#fff;color:#374151;border:1px solid #d1d5db;font-weight:600;font-size:14px;padding:11px}"
                + "</style></head><body><div class='box'><div class='ico'>&#128230;</div>"
                + "<div class='t'>连不上快递管家</div>"
                + "<div class='s'>请确认手机和 NAS 在同一个 WiFi 下，且服务已启动。</div>"
                + "<div class='u'>" + safe + "</div>"
                + "<input id='u' value=\"" + safe + "\" />"
                + "<button onclick=\"KuaidiAndroid.setServerUrl(document.getElementById('u').value)\">保存地址并重试</button>"
                + "<button class='b2' onclick=\"KuaidiAndroid.reload()\">重试</button>"
                + "</div></body></html>";
        webView.loadDataWithBaseURL(null, html, "text/html", "utf-8", null);
    }

    // ---------- 工具 ----------

    private String serverUrl() {
        String u = prefs.getString(KEY_URL, DEFAULT_URL);
        if (u == null || u.trim().isEmpty()) u = DEFAULT_URL;
        return u;
    }

    private String normalizeUrl(String raw) {
        if (raw == null) return null;
        String u = raw.trim();
        if (u.isEmpty()) return null;
        if (!u.startsWith("http://") && !u.startsWith("https://")) u = "http://" + u;
        while (u.endsWith("/")) u = u.substring(0, u.length() - 1);
        return u;
    }

    private boolean isSameServer(Uri uri) {
        try {
            Uri cur = Uri.parse(serverUrl());
            return TextUtils.equals(uri.getHost(), cur.getHost()) && uri.getPort() == cur.getPort();
        } catch (Exception e) {
            return false;
        }
    }

    private void toastInternal(String msg) {
        try {
            Toast.makeText(this, msg, Toast.LENGTH_SHORT).show();
        } catch (Exception ignored) {
        }
    }

    // ---------- 生命周期 ----------

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_FILE) {
            if (fileCallback != null) {
                fileCallback.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(resultCode, data));
                fileCallback = null;
            }
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override
    public void onBackPressed() {
        if (!showingError && webView.canGoBack()) {
            webView.goBack();
            return;
        }
        long now = System.currentTimeMillis();
        if (now - lastBackAt < 2000) {
            super.onBackPressed();
            return;
        }
        lastBackAt = now;
        toastInternal("再按一次退出");
    }

    @Override
    protected void onDestroy() {
        try {
            if (webView != null) {
                webView.removeJavascriptInterface("KuaidiAndroid");
                webView.destroy();
            }
        } catch (Exception ignored) {
        }
        super.onDestroy();
    }
}
