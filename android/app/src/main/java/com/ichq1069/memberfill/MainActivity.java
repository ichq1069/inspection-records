package com.ichq1069.memberfill;

import android.Manifest;
import android.app.Activity;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ClipData;
import android.content.ContentResolver;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Matrix;
import android.media.ExifInterface;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkInfo;
import android.net.NetworkRequest;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.provider.Settings;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

import androidx.core.app.NotificationCompat;
import androidx.core.content.FileProvider;
import androidx.webkit.WebViewAssetLoader;

import com.google.android.gms.tasks.OnFailureListener;
import com.google.android.gms.tasks.OnSuccessListener;
import com.google.mlkit.vision.common.InputImage;
import com.google.mlkit.vision.text.Text;
import com.google.mlkit.vision.text.TextRecognition;
import com.google.mlkit.vision.text.TextRecognizer;
import com.google.mlkit.vision.text.chinese.ChineseTextRecognizerOptions;

import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.ByteBuffer;
import java.nio.charset.Charset;
import java.nio.charset.CharsetDecoder;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/**
 * 队员填报 Android 壳：用 WebViewAssetLoader 从安装包 assets（= 仓库 src/fill_web）加载离线 SPA，
 * 页面来源 http://appassets.androidplatform.net/assets/index.html（本地拦截，不联网），
 * 业务数据（表单快照/草稿/待同步记录/照片附件 Blob）保存在 WebView 的 IndexedDB（应用私有目录）。
 * 同步时页面请求局域网主程序 http://<IP>:8765（服务端已开 CORS + OPTIONS）。
 */
public class MainActivity extends Activity {
    private static final String START_URL = "http://appassets.androidplatform.net/assets/index.html";
    private static final String ASSET_DOMAIN = "appassets.androidplatform.net";
    private static final int REQ_FILE = 1001;
    private static final int REQ_SCAN = 1002;
    private static final int REQ_NOTIF = 1003;
    private static final int REQ_OCR_CAMERA = 1004;
    private static final int REQ_OCR_GALLERY = 1005;
    private static final int REQ_CAMERA_PERM = 1006;
    private static final String NOTIF_CHANNEL = "memberfill_msg";

    private WebView webView;
    private ValueCallback<Uri[]> fileCallback;
    private Uri cameraUri;
    private File cameraFile;
    private volatile boolean downloadingUpdate = false;
    private String pendingInstallPath = null;
    private String pendingNotifTitle = "";
    private String pendingNotifBody = "";
    private String pendingNotifTag = "";
    private boolean notifPermissionAsked = false;
    private int notifSeq = 0;
    private ConnectivityManager connMgr;
    private ConnectivityManager.NetworkCallback netCallback;
    private TextRecognizer ocrRecognizer;
    private Uri ocrCameraUri;
    private File ocrCameraFile;
    private String ocrPendingReqId = "";
    private boolean ocrPendingCamera = false;
    private volatile String pendingShareName = "";
    private volatile String pendingShareText = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        try {
            getWindow().setStatusBarColor(Color.parseColor("#0f1e35"));
            getWindow().setNavigationBarColor(Color.parseColor("#ffffff"));
        } catch (Exception ignored) {
        }

        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#f1f4f9"));
        webView.setLayoutParams(new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        WebSettings s = webView.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);
        s.setLoadsImagesAutomatically(true);
        s.setJavaScriptCanOpenWindowsAutomatically(false);

        // 仅暴露一个「扫码配对」方法给页面（APK 设置页的「扫码配对」按钮调用）
        webView.addJavascriptInterface(new ScanBridge(), "XFNative");
        registerNetworkMonitor();

        final WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
                .setDomain(ASSET_DOMAIN)
                .setHttpAllowed(true)
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return loader.shouldInterceptRequest(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri u = request.getUrl();
                if (u != null && ASSET_DOMAIN.equals(u.getHost())) {
                    return false;
                }
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, u));
                } catch (Exception ignored) {
                }
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                // 把当前 APK 的版本号注入页面：用于队站信息展示与「发现新版本」提示
                try {
                    android.content.pm.PackageInfo pi = getPackageManager().getPackageInfo(getPackageName(), 0);
                    long vc = (android.os.Build.VERSION.SDK_INT >= 28) ? pi.getLongVersionCode() : pi.versionCode;
                    String vn = pi.versionName == null ? "" : pi.versionName;
                    String defUrl = "";
                    try {
                        defUrl = getString(R.string.default_server_url);
                    } catch (Exception ignored2) {
                    }
                    String defCloudUrl = "";
                    String defCloudToken = "";
                    try {
                        defCloudUrl = getString(R.string.default_cloud_bundle_url);
                    } catch (Exception ignored3) {
                    }
                    try {
                        defCloudToken = decodeDefaultCloudToken(getString(R.string.default_cloud_token));
                    } catch (Exception ignored4) {
                    }
                    view.evaluateJavascript("window.XFAppVersion=" + JSONObject.quote(vn) + ";window.XFNativeVersionCode=" + vc + ";window.XFDefaultServer=" + JSONObject.quote(defUrl) + ";window.XFDefaultCloudUrl=" + JSONObject.quote(defCloudUrl == null ? "" : defCloudUrl) + ";window.XFDefaultCloudToken=" + JSONObject.quote(defCloudToken == null ? "" : defCloudToken) + ";", null);
                } catch (Exception ignored) {
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (fileCallback != null) {
                    try {
                        fileCallback.onReceiveValue(null);
                    } catch (Exception ignored) {
                    }
                }
                fileCallback = callback;
                cameraUri = null;
                cameraFile = null;
                try {
                    Intent content = params.createIntent();
                    content.addCategory(Intent.CATEGORY_OPENABLE);
                    boolean wantsImage = acceptsImage(params);
                    if (wantsImage) {
                        Intent camera = buildCameraIntent();
                        Intent chooser;
                        if (camera != null) {
                            chooser = Intent.createChooser(content, "选择照片（相册 / 拍照）");
                            chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{camera});
                        } else {
                            chooser = Intent.createChooser(content, "选择照片");
                        }
                        startActivityForResult(chooser, REQ_FILE);
                    } else {
                        startActivityForResult(Intent.createChooser(content, "选择文件"), REQ_FILE);
                    }
                    return true;
                } catch (Exception e) {
                    fileCallback = null;
                    try {
                        callback.onReceiveValue(null);
                    } catch (Exception ignored) {
                    }
                    return false;
                }
            }
        });

        setContentView(webView);
        handleShareIntent(getIntent());
        if (savedInstanceState != null) {
            try {
                if (webView.restoreState(savedInstanceState) != null) {
                    emitShareEvent();
                    return;
                }
            } catch (Exception ignored) {
            }
        }
        webView.loadUrl(START_URL);
    }

    /** 当前是否有可用网络（WiFi / 移动数据）；查询失败时按有网处理，避免误报离线 */
    private boolean isNetworkOnlineNative() {
        try {
            if (connMgr == null) {
                connMgr = (ConnectivityManager) getSystemService(CONNECTIVITY_SERVICE);
            }
            if (connMgr == null) {
                return true;
            }
            if (android.os.Build.VERSION.SDK_INT >= 23) {
                Network n = connMgr.getActiveNetwork();
                if (n == null) {
                    return false;
                }
                NetworkCapabilities c = connMgr.getNetworkCapabilities(n);
                return c != null && c.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET);
            } else {
                NetworkInfo ni = connMgr.getActiveNetworkInfo();
                return ni != null && ni.isConnected();
            }
        } catch (Exception e) {
            return true;
        }
    }

    /** 通过 evaluateJavascript 通知页面网络变化：window.XFNetEvent(true/false) */
    private void emitNetEvent(final boolean online) {
        try {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        if (webView == null) {
                            return;
                        }
                        webView.evaluateJavascript("window.XFNetEvent && window.XFNetEvent(" + (online ? "true" : "false") + ");", null);
                    } catch (Exception ignored) {
                    }
                }
            });
        } catch (Exception ignored) {
        }
    }

    /** 监听系统网络变化：连上 WiFi / 断开 WiFi 时立即通知页面更新在线状态并自动检查 */
    private void registerNetworkMonitor() {
        try {
            connMgr = (ConnectivityManager) getSystemService(CONNECTIVITY_SERVICE);
            if (connMgr == null) {
                return;
            }
            netCallback = new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(Network network) {
                    emitNetEvent(isNetworkOnlineNative());
                }

                @Override
                public void onLost(Network network) {
                    emitNetEvent(isNetworkOnlineNative());
                }

                @Override
                public void onCapabilitiesChanged(Network network, NetworkCapabilities caps) {
                    boolean ok = caps != null && caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET);
                    emitNetEvent(ok && isNetworkOnlineNative());
                }
            };
            NetworkRequest req = new NetworkRequest.Builder()
                    .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                    .build();
            connMgr.registerNetworkCallback(req, netCallback);
        } catch (Exception ignored) {
        }
    }

    /** 从其他应用分享 / 打开文件（营业执照、JSON 表单等）：读取 URI 或文本，待页面通过 consumeSharedJson 取走 */
    private void handleShareIntent(Intent intent) {
        if (intent == null) {
            return;
        }
        try {
            String action = intent.getAction();
            if (Intent.ACTION_VIEW.equals(action)) {
                Uri uri = intent.getData();
                if (uri != null) {
                    loadSharedUri(uri);
                }
            } else if (Intent.ACTION_SEND.equals(action)) {
                Uri stream = null;
                try {
                    stream = intent.getParcelableExtra(Intent.EXTRA_STREAM);
                } catch (Exception ignored) {
                }
                if (stream == null) {
                    try {
                        ClipData clip = intent.getClipData();
                        if (clip != null && clip.getItemCount() > 0) {
                            stream = clip.getItemAt(0).getUri();
                        }
                    } catch (Exception ignored) {
                    }
                }
                if (stream != null) {
                    loadSharedUri(stream);
                } else {
                    String txt = intent.getStringExtra(Intent.EXTRA_TEXT);
                    if (txt != null) {
                        String t = txt.trim();
                        if ((t.startsWith("{") || t.startsWith("[")) && t.length() <= 3 * 1024 * 1024) {
                            pendingShareName = "分享的文本.json";
                            pendingShareText = t;
                        }
                    }
                }
            }
        } catch (Exception ignored) {
        }
    }

    private void loadSharedUri(Uri uri) {
        try {
            String name = "分享的文件.json";
            try {
                ContentResolver cr = getContentResolver();
                Cursor cur = cr.query(uri, null, null, null, null);
                if (cur != null) {
                    try {
                        if (cur.moveToFirst()) {
                            int idx = cur.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                            if (idx >= 0) {
                                String dn = cur.getString(idx);
                                if (dn != null && !dn.trim().isEmpty()) {
                                    name = dn.trim();
                                }
                            }
                        }
                    } finally {
                        try {
                            cur.close();
                        } catch (Exception ignored) {
                        }
                    }
                }
            } catch (Exception ignored) {
            }
            if (name == null || name.trim().isEmpty()) {
                String lp = uri.getLastPathSegment();
                if (lp != null && !lp.trim().isEmpty()) {
                    name = lp.trim();
                }
            }
            byte[] data = readStreamLimited(uri, 3 * 1024 * 1024);
            if (data == null || data.length == 0) {
                return;
            }
            String text = decodeShareBytes(data);
            if (text == null || text.trim().isEmpty()) {
                return;
            }
            pendingShareName = name;
            pendingShareText = text;
        } catch (Exception ignored) {
        }
    }

    private byte[] readStreamLimited(Uri uri, int maxBytes) {
        InputStream in = null;
        try {
            in = getContentResolver().openInputStream(uri);
            if (in == null) {
                return null;
            }
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            int total = 0;
            while ((n = in.read(buf)) > 0) {
                total += n;
                if (total > maxBytes) {
                    return null;
                }
                bos.write(buf, 0, n);
            }
            return bos.toByteArray();
        } catch (Exception e) {
            return null;
        } finally {
            if (in != null) {
                try {
                    in.close();
                } catch (Exception ignored) {
                }
            }
        }
    }

    private String decodeShareBytes(byte[] data) {
        int off = 0;
        if (data.length >= 3 && (data[0] & 0xFF) == 0xEF && (data[1] & 0xFF) == 0xBB && (data[2] & 0xFF) == 0xBF) {
            off = 3;
        }
        try {
            CharsetDecoder dec = StandardCharsets.UTF_8.newDecoder();
            dec.onMalformedInput(CodingErrorAction.REPORT);
            dec.onUnmappableCharacter(CodingErrorAction.REPORT);
            return dec.decode(ByteBuffer.wrap(data, off, data.length - off)).toString();
        } catch (Exception e) {
            try {
                return new String(data, off, data.length - off, Charset.forName("GB18030"));
            } catch (Exception e2) {
                return new String(data, StandardCharsets.UTF_8);
            }
        }
    }

    private void emitShareEvent() {
        try {
            if (webView == null || pendingShareText == null || pendingShareText.isEmpty()) {
                return;
            }
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        if (webView != null) {
                            webView.evaluateJavascript("window.XFShareEvent && window.XFShareEvent();", null);
                        }
                    } catch (Exception ignored) {
                    }
                }
            });
        } catch (Exception ignored) {
        }
    }

    private synchronized TextRecognizer getOcrRecognizer() {
        if (ocrRecognizer == null) {
            ocrRecognizer = TextRecognition.getClient(new ChineseTextRecognizerOptions.Builder().build());
        }
        return ocrRecognizer;
    }

    private Bitmap fixImageOrientation(byte[] bytes, Bitmap bmp) {
        try {
            ExifInterface exif = new ExifInterface(new ByteArrayInputStream(bytes));
            int ori = exif.getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL);
            int deg = 0;
            if (ori == ExifInterface.ORIENTATION_ROTATE_90) {
                deg = 90;
            } else if (ori == ExifInterface.ORIENTATION_ROTATE_180) {
                deg = 180;
            } else if (ori == ExifInterface.ORIENTATION_ROTATE_270) {
                deg = 270;
            }
            if (deg == 0) {
                return bmp;
            }
            Matrix m = new Matrix();
            m.postRotate(deg);
            Bitmap out = Bitmap.createBitmap(bmp, 0, 0, bmp.getWidth(), bmp.getHeight(), m, true);
            if (out != bmp) {
                try {
                    bmp.recycle();
                } catch (Exception ignored) {
                }
            }
            return out;
        } catch (Exception e) {
            return bmp;
        }
    }

    /** OCR 识别结果回调页面：window.XFOcrEvent({id, ok, text, error}) */
    private void emitOcrEvent(final String reqId, final boolean ok, final String text, final String error) {
        try {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        if (webView == null) {
                            return;
                        }
                        JSONObject o = new JSONObject();
                        o.put("id", reqId == null ? "" : reqId);
                        o.put("ok", ok);
                        o.put("text", text == null ? "" : text);
                        o.put("error", error == null ? "" : error);
                        webView.evaluateJavascript("window.XFOcrEvent && window.XFOcrEvent(" + o.toString() + ");", null);
                    } catch (Exception ignored) {
                    }
                }
            });
        } catch (Exception ignored) {
        }
    }

    /** 启动原生相机拍摄营业执照（先申请相机权限） */
    private void startOcrCamera(final String reqId) {
        try {
            if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
                ocrPendingReqId = reqId == null ? "" : reqId;
                ocrPendingCamera = true;
                requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_CAMERA_PERM);
                return;
            }
        } catch (Exception ignored) {
        }
        launchOcrCamera(reqId);
    }

    private void launchOcrCamera(final String reqId) {
        String rid = reqId == null ? "" : reqId;
        try {
            File dir = new File(getCacheDir(), "capture");
            if (!dir.exists() && !dir.mkdirs()) {
                emitOcrEvent(rid, false, "", "无法创建拍照目录");
                return;
            }
            File f = new File(dir, "ocr_" + System.currentTimeMillis() + ".jpg");
            Uri u = FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", f);
            ocrCameraFile = f;
            ocrCameraUri = u;
            ocrPendingReqId = rid;
            ocrPendingCamera = false;
            Intent i = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            i.putExtra(MediaStore.EXTRA_OUTPUT, u);
            i.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivityForResult(i, REQ_OCR_CAMERA);
        } catch (Exception e) {
            ocrCameraUri = null;
            ocrCameraFile = null;
            ocrPendingReqId = "";
            String msg = (e == null || e.getMessage() == null || e.getMessage().trim().isEmpty())
                    ? "未找到可用的相机应用" : e.getMessage();
            emitOcrEvent(rid, false, "", "无法启动相机：" + msg);
        }
    }

    /** 从系统相册 / 文件选择器选择营业执照图片 */
    private void startOcrGallery(final String reqId) {
        String rid = reqId == null ? "" : reqId;
        try {
            Intent i = new Intent(Intent.ACTION_GET_CONTENT);
            i.setType("image/*");
            i.addCategory(Intent.CATEGORY_OPENABLE);
            ocrPendingReqId = rid;
            ocrPendingCamera = false;
            startActivityForResult(Intent.createChooser(i, "选择营业执照图片"), REQ_OCR_GALLERY);
        } catch (Exception e) {
            ocrPendingReqId = "";
            String msg = (e == null || e.getMessage() == null || e.getMessage().trim().isEmpty())
                    ? "未找到可用的相册应用" : e.getMessage();
            emitOcrEvent(rid, false, "", "无法打开相册：" + msg);
        }
    }

    /** 对图片数据（dataURL base64）执行离线 OCR，结果通过 window.XFOcrEvent 回调 */
    private void runOcrDataUrl(final String rawData, final String reqId) {
        final String rid = reqId == null ? "" : reqId;
        final String raw = rawData == null ? "" : rawData;
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                final TextRecognizer rec;
                try {
                    rec = getOcrRecognizer();
                } catch (Exception e) {
                    emitOcrEvent(rid, false, "", "初始化文字识别失败：" + (e == null ? "未知错误" : e.getMessage()));
                    return;
                }
                new Thread(new Runnable() {
                    @Override
                    public void run() {
                        try {
                            String b64 = raw;
                            int comma = b64.indexOf(',');
                            if (b64.startsWith("data:") && comma >= 0) {
                                b64 = b64.substring(comma + 1);
                            }
                            byte[] bytes = Base64.decode(b64, Base64.DEFAULT);
                            if (bytes == null || bytes.length == 0) {
                                emitOcrEvent(rid, false, "", "图片数据为空");
                                return;
                            }
                            if (bytes.length > 12 * 1024 * 1024) {
                                emitOcrEvent(rid, false, "", "图片过大（超过 12MB）");
                                return;
                            }
                            BitmapFactory.Options probe = new BitmapFactory.Options();
                            probe.inJustDecodeBounds = true;
                            BitmapFactory.decodeByteArray(bytes, 0, bytes.length, probe);
                            int maxSide = Math.max(probe.outWidth, probe.outHeight);
                            int sample = 1;
                            while (maxSide > 0 && (maxSide / sample) > 2400) {
                                sample *= 2;
                            }
                            BitmapFactory.Options opts = new BitmapFactory.Options();
                            opts.inSampleSize = sample;
                            Bitmap bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opts);
                            if (bmp == null) {
                                emitOcrEvent(rid, false, "", "无法解析图片，请确认选择了有效的图片文件");
                                return;
                            }
                            bmp = fixImageOrientation(bytes, bmp);
                            InputImage image = InputImage.fromBitmap(bmp, 0);
                            rec.process(image).addOnSuccessListener(new OnSuccessListener<Text>() {
                                @Override
                                public void onSuccess(Text text) {
                                    String all = text == null ? "" : text.getText();
                                    emitOcrEvent(rid, true, all == null ? "" : all, "");
                                }
                            }).addOnFailureListener(new OnFailureListener() {
                                @Override
                                public void onFailure(Exception e) {
                                    emitOcrEvent(rid, false, "", "识别失败：" + (e == null ? "未知错误" : e.getMessage()));
                                }
                            });
                        } catch (Exception e) {
                            emitOcrEvent(rid, false, "", "识别失败：" + (e == null ? "未知错误" : e.getMessage()));
                        }
                    }
                }).start();
            }
        });
    }

    /** 解码构建时加密注入的默认云端访问令牌（enc1: + XOR + Base64）；兼容直接填写明文 */
    private String decodeDefaultCloudToken(String raw) {
        String s = raw == null ? "" : raw.trim();
        if (s.isEmpty()) {
            return "";
        }
        if (!s.startsWith("enc1:")) {
            return s;
        }
        try {
            byte[] data = Base64.decode(s.substring(5), Base64.DEFAULT);
            byte[] key = "xf-member-fill-cloud-v1".getBytes(StandardCharsets.UTF_8);
            if (key.length == 0) {
                return "";
            }
            byte[] out = new byte[data.length];
            for (int i = 0; i < data.length; i++) {
                out[i] = (byte) (data[i] ^ key[i % key.length]);
            }
            return new String(out, StandardCharsets.UTF_8);
        } catch (Exception e) {
            return "";
        }
    }

    private boolean acceptsImage(WebChromeClient.FileChooserParams params) {
        try {
            String[] types = params.getAcceptTypes();
            if (types == null) {
                return false;
            }
            for (String t : types) {
                if (t != null && t.toLowerCase().contains("image")) {
                    return true;
                }
            }
        } catch (Exception ignored) {
        }
        return false;
    }

    private Intent buildCameraIntent() {
        try {
            File dir = new File(getCacheDir(), "capture");
            if (!dir.exists() && !dir.mkdirs()) {
                return null;
            }
            cameraFile = new File(dir, "photo_" + System.currentTimeMillis() + ".jpg");
            cameraUri = FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", cameraFile);
            Intent i = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            i.putExtra(MediaStore.EXTRA_OUTPUT, cameraUri);
            i.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            if (i.resolveActivity(getPackageManager()) == null) {
                cameraUri = null;
                cameraFile = null;
                return null;
            }
            return i;
        } catch (Exception e) {
            cameraUri = null;
            cameraFile = null;
            return null;
        }
    }

    private class ScanBridge {
        @JavascriptInterface
        public void scanPair() {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        startActivityForResult(new Intent(MainActivity.this, ScanActivity.class), REQ_SCAN);
                    } catch (Exception ignored) {
                    }
                }
            });
        }

        /** 页面查询当前是否有可用网络（WiFi / 移动数据） */
        @JavascriptInterface
        public boolean isNetworkOnline() {
            return isNetworkOnlineNative();
        }

        /** 页面启动 / 回到前台时取走通过分享 / 打开方式传入的 JSON 文件（JSON 字符串 {"name","text"}；无则返回空串） */
        @JavascriptInterface
        public String consumeSharedJson() {
            String text = pendingShareText;
            if (text == null || text.isEmpty()) {
                return "";
            }
            String name = pendingShareName == null ? "" : pendingShareName;
            pendingShareText = "";
            pendingShareName = "";
            try {
                JSONObject o = new JSONObject();
                o.put("name", name);
                o.put("text", text);
                return o.toString();
            } catch (Exception e) {
                return "";
            }
        }

        /** 离线 OCR 识别营业执照图片（dataURL base64）；结果通过 window.XFOcrEvent 回调页面 */
        @JavascriptInterface
        public void ocrImageBase64(final String rawData, final String reqId) {
            runOcrDataUrl(rawData == null ? "" : rawData, reqId == null ? "" : reqId);
        }

        /** 营业执照识别：直接调用原生相机（camera）或系统相册（gallery），结果通过 window.XFOcrEvent 回调页面 */
        @JavascriptInterface
        public void ocrLicenseImage(final String source, final String reqId) {
            final String rid = reqId == null ? "" : reqId;
            final String src = source == null ? "" : source.trim().toLowerCase();
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    if ("camera".equals(src)) {
                        startOcrCamera(rid);
                    } else {
                        startOcrGallery(rid);
                    }
                }
            });
        }

        /** 发送 Android 系统通知（待办事项 / 记录退回 / 到期提醒）；Android 13+ 首次会请求通知权限 */
        @JavascriptInterface
        public void notifyMessage(final String title, final String body, final String tag) {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        showOrRequestNotification(title == null ? "队员填报提醒" : title,
                                body == null ? "" : body, tag == null ? "" : tag);
                    } catch (Exception ignored) {
                    }
                }
            });
        }

        /**
         * 应用内下载 APK 并调起系统安装：支持局域网 /fill/app.apk 或云端 Release 的 .apk 直链。
         * 下载在后台线程完成，结果通过 window.XFUpdateEvent({phase,message}) 回调页面提示。
         */
        @JavascriptInterface
        public void installUpdate(final String rawUrl) {
            final String urlStr = rawUrl == null ? "" : rawUrl.trim();
            if (!(urlStr.startsWith("http://") || urlStr.startsWith("https://"))) {
                emitUpdateEvent("error", "更新地址无效（需要 http 或 https 链接）");
                return;
            }
            if (downloadingUpdate) {
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        try {
                            Toast.makeText(MainActivity.this, "正在下载更新，请稍候…", Toast.LENGTH_SHORT).show();
                        } catch (Exception ignored) {
                        }
                    }
                });
                return;
            }
            downloadingUpdate = true;
            emitUpdateEvent("start", "开始下载更新…");
            new Thread(new Runnable() {
                @Override
                public void run() {
                    File tmpFile = null;
                    HttpURLConnection conn = null;
                    try {
                        File dir = new File(getCacheDir(), "update");
                        if (!dir.exists() && !dir.mkdirs()) {
                            throw new Exception("无法创建更新目录");
                        }
                        File apkFile = new File(dir, "update.apk");
                        tmpFile = new File(dir, "update.apk.part");
                        if (tmpFile.exists()) {
                            tmpFile.delete();
                        }
                        conn = (HttpURLConnection) new URL(urlStr).openConnection();
                        conn.setConnectTimeout(15000);
                        conn.setReadTimeout(60000);
                        conn.setInstanceFollowRedirects(true);
                        conn.setRequestProperty("User-Agent", "MemberFill-Android/" + getSelfVersionName());
                        conn.setRequestProperty("Accept", "application/octet-stream, application/vnd.android.package-archive, */*");
                        int code = conn.getResponseCode();
                        if (code != HttpURLConnection.HTTP_OK) {
                            throw new Exception("下载失败：HTTP " + code);
                        }
                        long total = -1;
                        try {
                            total = conn.getContentLengthLong();
                        } catch (Exception ignored) {
                            total = -1;
                        }
                        if (total > 100L * 1024 * 1024) {
                            throw new Exception("安装包过大，已取消下载");
                        }
                        InputStream in = new BufferedInputStream(conn.getInputStream());
                        FileOutputStream out = new FileOutputStream(tmpFile);
                        byte[] buf = new byte[16384];
                        long got = 0;
                        int lastPct = -1;
                        int n;
                        while ((n = in.read(buf)) > 0) {
                            out.write(buf, 0, n);
                            got += n;
                            if (got > 100L * 1024 * 1024) {
                                throw new Exception("安装包过大，已取消下载");
                            }
                            if (total > 0) {
                                int pct = (int) (got * 100 / total);
                                if (pct >= lastPct + 20) {
                                    lastPct = pct;
                                    emitUpdateEvent("progress", "正在下载更新 " + pct + "%");
                                }
                            }
                        }
                        out.flush();
                        out.close();
                        in.close();
                        conn.disconnect();
                        conn = null;
                        if (got < 1024) {
                            throw new Exception("下载的文件不是有效的 APK（链接可能指向网页而不是安装包）");
                        }
                        if (apkFile.exists()) {
                            apkFile.delete();
                        }
                        if (!tmpFile.renameTo(apkFile)) {
                            throw new Exception("保存更新文件失败");
                        }
                        tmpFile = null;
                        emitUpdateEvent("done", "更新下载完成，正在打开安装…");
                        final File ready = apkFile;
                        runOnUiThread(new Runnable() {
                            @Override
                            public void run() {
                                startInstallApk(ready);
                            }
                        });
                    } catch (Exception e) {
                        if (conn != null) {
                            try {
                                conn.disconnect();
                            } catch (Exception ignored) {
                            }
                        }
                        if (tmpFile != null && tmpFile.exists()) {
                            try {
                                tmpFile.delete();
                            } catch (Exception ignored) {
                            }
                        }
                        String m = e.getMessage();
                        emitUpdateEvent("error", m == null || m.length() == 0 ? "下载更新失败" : m);
                    } finally {
                        downloadingUpdate = false;
                    }
                }
            }, "xf-update-download").start();
        }
    }

    private void ensureNotifChannel() {
        try {
            if (android.os.Build.VERSION.SDK_INT >= 26) {
                NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
                if (nm != null && nm.getNotificationChannel(NOTIF_CHANNEL) == null) {
                    NotificationChannel ch = new NotificationChannel(NOTIF_CHANNEL, "待办与消息", NotificationManager.IMPORTANCE_HIGH);
                    ch.setDescription("待办事项、记录退回与系统提醒");
                    nm.createNotificationChannel(ch);
                }
            }
        } catch (Exception ignored) {
        }
    }

    private void showOrRequestNotification(String title, String body, String tag) {
        if (android.os.Build.VERSION.SDK_INT >= 33) {
            try {
                if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                    pendingNotifTitle = title;
                    pendingNotifBody = body;
                    pendingNotifTag = tag;
                    if (!notifPermissionAsked) {
                        notifPermissionAsked = true;
                        requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIF);
                    }
                    return;
                }
            } catch (Exception ignored) {
            }
        }
        postSystemNotification(title, body, tag);
    }

    private void postSystemNotification(String title, String body, String tag) {
        try {
            ensureNotifChannel();
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (nm == null) {
                return;
            }
            Intent intent = new Intent(this, MainActivity.class);
            intent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent pi = PendingIntent.getActivity(this, 0, intent,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            NotificationCompat.Builder b = new NotificationCompat.Builder(this, NOTIF_CHANNEL)
                    .setSmallIcon(R.drawable.ic_notify)
                    .setContentTitle(title == null || title.length() == 0 ? "队员填报提醒" : title)
                    .setContentText(body == null ? "" : body)
                    .setStyle(new NotificationCompat.BigTextStyle().bigText(body == null ? "" : body))
                    .setAutoCancel(true)
                    .setPriority(NotificationCompat.PRIORITY_HIGH)
                    .setContentIntent(pi);
            int id = 2000 + (Math.abs((tag == null ? "" : tag).hashCode()) % 100000) + (notifSeq++ % 3);
            nm.notify(id, b.build());
        } catch (Exception ignored) {
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_CAMERA_PERM) {
            boolean granted = false;
            try {
                granted = grantResults != null && grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED;
            } catch (Exception ignored) {
            }
            String rid = ocrPendingReqId == null ? "" : ocrPendingReqId;
            boolean wasCam = ocrPendingCamera;
            ocrPendingReqId = "";
            ocrPendingCamera = false;
            if (wasCam) {
                if (granted) {
                    launchOcrCamera(rid);
                } else {
                    emitOcrEvent(rid, false, "", "需要相机权限才能拍照识别营业执照，请在系统设置中允许相机权限或改用「从相册选择」");
                }
            }
            return;
        }
        if (requestCode == REQ_NOTIF) {
            try {
                if (grantResults != null && grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                    if (pendingNotifTitle != null && pendingNotifTitle.length() > 0) {
                        postSystemNotification(pendingNotifTitle, pendingNotifBody, pendingNotifTag);
                    }
                }
            } catch (Exception ignored) {
            }
            pendingNotifTitle = "";
            pendingNotifBody = "";
            pendingNotifTag = "";
        }
    }

    private String getSelfVersionName() {
        try {
            android.content.pm.PackageInfo pi = getPackageManager().getPackageInfo(getPackageName(), 0);
            return pi.versionName == null ? "1.0" : pi.versionName;
        } catch (Exception e) {
            return "1.0";
        }
    }

    private void emitUpdateEvent(final String phase, final String message) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (webView == null) {
                    return;
                }
                try {
                    String js = "window.XFUpdateEvent && window.XFUpdateEvent({phase:" + JSONObject.quote(phase) + ",message:" + JSONObject.quote(message == null ? "" : message) + "});";
                    webView.evaluateJavascript(js, null);
                } catch (Exception ignored) {
                }
            }
        });
    }

    private void startInstallApk(File apkFile) {
        if (apkFile == null || !apkFile.exists() || apkFile.length() <= 0) {
            emitUpdateEvent("error", "更新文件不存在，请重新下载");
            return;
        }
        if (android.os.Build.VERSION.SDK_INT >= 26) {
            boolean canInstall;
            try {
                canInstall = getPackageManager().canRequestPackageInstalls();
            } catch (Exception e) {
                canInstall = false;
            }
            if (!canInstall) {
                pendingInstallPath = apkFile.getAbsolutePath();
                emitUpdateEvent("permission", "请在系统设置中允许「队员填报」安装未知应用，返回后自动安装");
                try {
                    Intent i = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName()));
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(i);
                } catch (Exception e) {
                    pendingInstallPath = null;
                    emitUpdateEvent("error", "无法打开「安装未知应用」权限设置，请手动授权后重试");
                }
                return;
            }
        }
        launchInstallIntent(apkFile);
    }

    private void launchInstallIntent(File apkFile) {
        try {
            Uri apkUri = FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", apkFile);
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(apkUri, "application/vnd.android.package-archive");
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (Exception e) {
            String m = e.getMessage();
            emitUpdateEvent("error", "无法打开安装界面：" + (m == null || m.length() == 0 ? "未知错误" : m));
        }
    }

    private void resumePendingInstall() {
        if (pendingInstallPath != null) {
            final String path = pendingInstallPath;
            pendingInstallPath = null;
            File f = new File(path);
            if (!f.exists()) {
                emitUpdateEvent("error", "更新文件已不存在，请重新下载");
                return;
            }
            boolean canInstall = true;
            if (android.os.Build.VERSION.SDK_INT >= 26) {
                try {
                    canInstall = getPackageManager().canRequestPackageInstalls();
                } catch (Exception e) {
                    canInstall = false;
                }
            }
            if (canInstall) {
                startInstallApk(f);
            } else {
                emitUpdateEvent("error", "未允许安装未知应用，已取消本次更新（授权后可稍后重试）");
            }
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_OCR_CAMERA || requestCode == REQ_OCR_GALLERY) {
            String rid = ocrPendingReqId == null ? "" : ocrPendingReqId;
            ocrPendingReqId = "";
            ocrPendingCamera = false;
            Uri uri = null;
            if (resultCode == RESULT_OK) {
                if (requestCode == REQ_OCR_CAMERA) {
                    if (ocrCameraFile != null && ocrCameraFile.exists() && ocrCameraFile.length() > 0) {
                        uri = ocrCameraUri;
                    }
                } else if (data != null) {
                    if (data.getData() != null) {
                        uri = data.getData();
                    } else if (data.getClipData() != null && data.getClipData().getItemCount() > 0) {
                        uri = data.getClipData().getItemAt(0).getUri();
                    }
                }
            }
            File camFile = ocrCameraFile;
            ocrCameraUri = null;
            ocrCameraFile = null;
            if (uri == null) {
                if (camFile != null && camFile.exists() && camFile.length() == 0) {
                    try {
                        camFile.delete();
                    } catch (Exception ignored) {
                    }
                }
                emitOcrEvent(rid, false, "", "已取消选择图片");
                return;
            }
            try {
                byte[] bytes = readStreamLimited(uri, 15 * 1024 * 1024);
                if (bytes == null || bytes.length == 0) {
                    emitOcrEvent(rid, false, "", "无法读取图片或图片过大（超过 15MB）");
                } else {
                    String b64 = Base64.encodeToString(bytes, Base64.NO_WRAP);
                    runOcrDataUrl("data:image/jpeg;base64," + b64, rid);
                }
            } catch (Exception e) {
                emitOcrEvent(rid, false, "", "读取图片失败：" + (e == null || e.getMessage() == null ? "未知错误" : e.getMessage()));
            }
            if (camFile != null && camFile.exists()) {
                try {
                    camFile.delete();
                } catch (Exception ignored) {
                }
            }
            return;
        }
        if (requestCode == REQ_SCAN) {
            if (webView != null) {
                String js;
                String text = (data != null) ? data.getStringExtra("text") : null;
                if (resultCode == RESULT_OK && text != null && text.length() > 0) {
                    js = "window.MF && MF.app && MF.app.onQrScanned && MF.app.onQrScanned(" + JSONObject.quote(text) + ");";
                } else {
                    String err = (data != null && data.getStringExtra("error") != null) ? data.getStringExtra("error") : "未扫描到二维码或已取消";
                    js = "window.MF && MF.ui && MF.ui.toast(" + JSONObject.quote(err) + ",'info');";
                }
                webView.evaluateJavascript(js, null);
            }
            return;
        }
        if (requestCode != REQ_FILE) {
            super.onActivityResult(requestCode, resultCode, data);
            return;
        }
        ValueCallback<Uri[]> cb = fileCallback;
        fileCallback = null;
        if (cb == null) {
            return;
        }
        List<Uri> uris = new ArrayList<>();
        boolean usedCamera = false;
        try {
            if (resultCode == RESULT_OK) {
                if (data != null) {
                    if (data.getClipData() != null) {
                        int n = data.getClipData().getItemCount();
                        for (int i = 0; i < n; i++) {
                            Uri u = data.getClipData().getItemAt(i).getUri();
                            if (u != null) {
                                uris.add(u);
                            }
                        }
                    } else if (data.getData() != null) {
                        uris.add(data.getData());
                    }
                }
                if (uris.isEmpty() && cameraUri != null && cameraFile != null && cameraFile.length() > 0) {
                    uris.add(cameraUri);
                    usedCamera = true;
                }
            }
        } catch (Exception ignored) {
        }
        if (cameraFile != null && !usedCamera && cameraFile.exists() && cameraFile.length() == 0) {
            try {
                cameraFile.delete();
            } catch (Exception ignored) {
            }
        }
        cameraUri = null;
        cameraFile = null;
        try {
            cb.onReceiveValue(uris.isEmpty() ? null : uris.toArray(new Uri[0]));
        } catch (Exception ignored) {
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        if (webView != null) {
            try {
                webView.saveState(outState);
            } catch (Exception ignored) {
            }
        }
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
            return;
        }
        super.onBackPressed();
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (webView != null) {
            webView.onPause();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (webView != null) {
            webView.onResume();
        }
        resumePendingInstall();
        try {
            emitNetEvent(isNetworkOnlineNative());
        } catch (Exception ignored) {
        }
        emitShareEvent();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        try {
            setIntent(intent);
        } catch (Exception ignored) {
        }
        handleShareIntent(intent);
        emitShareEvent();
    }

    @Override
    protected void onDestroy() {
        try {
            if (ocrRecognizer != null) {
                ocrRecognizer.close();
            }
        } catch (Exception ignored) {
        }
        ocrRecognizer = null;
        try {
            if (connMgr != null && netCallback != null) {
                connMgr.unregisterNetworkCallback(netCallback);
            }
        } catch (Exception ignored) {
        }
        netCallback = null;
        if (webView != null) {
            try {
                webView.stopLoading();
                webView.destroy();
            } catch (Exception ignored) {
            }
            webView = null;
        }
        super.onDestroy();
    }
}
