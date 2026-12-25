package com.ichq1069.memberfill;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import androidx.core.content.FileProvider;
import androidx.webkit.WebViewAssetLoader;

import org.json.JSONObject;

import java.io.File;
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

    private WebView webView;
    private ValueCallback<Uri[]> fileCallback;
    private Uri cameraUri;
    private File cameraFile;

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
                    view.evaluateJavascript("window.XFAppVersion=" + JSONObject.quote(vn) + ";window.XFNativeVersionCode=" + vc + ";window.XFDefaultServer=" + JSONObject.quote(defUrl) + ";", null);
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
        if (savedInstanceState != null) {
            try {
                if (webView.restoreState(savedInstanceState) != null) {
                    return;
                }
            } catch (Exception ignored) {
            }
        }
        webView.loadUrl(START_URL);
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
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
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
    }

    @Override
    protected void onDestroy() {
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
