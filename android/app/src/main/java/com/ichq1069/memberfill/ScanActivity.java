package com.ichq1069.memberfill;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.hardware.Camera;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.google.zxing.BarcodeFormat;
import com.google.zxing.BinaryBitmap;
import com.google.zxing.DecodeHintType;
import com.google.zxing.MultiFormatReader;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.Result;
import com.google.zxing.common.HybridBinarizer;

import java.util.ArrayList;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;

/** 原生相机扫码（仅用于扫描主程序的「配对二维码」）。扫码结果通过 Intent extra "text" 返回给 MainActivity。 */
public class ScanActivity extends Activity implements SurfaceHolder.Callback, Camera.PreviewCallback {
    private static final int REQ_CAMERA = 2001;
    private SurfaceView preview;
    private Camera camera;
    private final MultiFormatReader reader = new MultiFormatReader();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private boolean decoding = false;
    private boolean finished = false;
    private long lastDecodeAt = 0;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        preview = new SurfaceView(this);
        root.addView(preview, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        TextView tip = new TextView(this);
        tip.setText("将主程序上的配对二维码放入取景框内");
        tip.setTextColor(Color.WHITE);
        tip.setTextSize(16);
        tip.setGravity(Gravity.CENTER);
        tip.setPadding(24, 24, 24, 24);
        FrameLayout.LayoutParams tp = new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        tp.topMargin = 72;
        root.addView(tip, tp);
        setContentView(root);
        preview.getHolder().addCallback(this);
        Map<DecodeHintType, Object> hints = new EnumMap<>(DecodeHintType.class);
        List<BarcodeFormat> formats = new ArrayList<>();
        formats.add(BarcodeFormat.QR_CODE);
        hints.put(DecodeHintType.POSSIBLE_FORMATS, formats);
        hints.put(DecodeHintType.TRY_HARDER, Boolean.TRUE);
        reader.setHints(hints);
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_CAMERA);
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_CAMERA) {
            if (grantResults.length == 0 || grantResults[0] != PackageManager.PERMISSION_GRANTED) {
                Intent out = new Intent();
                out.putExtra("error", "未授予相机权限，无法扫码");
                setResult(RESULT_CANCELED, out);
                finish();
            }
        }
    }

    private int findBackCamera() {
        int count = Camera.getNumberOfCameras();
        Camera.CameraInfo info = new Camera.CameraInfo();
        for (int i = 0; i < count; i++) {
            Camera.getCameraInfo(i, info);
            if (info.facing == Camera.CameraInfo.CAMERA_FACING_BACK) {
                return i;
            }
        }
        return 0;
    }

    private void startCamera() {
        if (camera != null || finished) {
            return;
        }
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            return;
        }
        try {
            int camId = findBackCamera();
            camera = Camera.open(camId);
            Camera.Parameters p = camera.getParameters();
            try {
                List<String> modes = p.getSupportedFocusModes();
                if (modes != null && modes.contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE)) {
                    p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
                }
            } catch (Exception ignored) {
            }
            try {
                List<Camera.Size> sizes = p.getSupportedPreviewSizes();
                Camera.Size best = null;
                if (sizes != null) {
                    for (Camera.Size s : sizes) {
                        if (s.width <= 1280 && s.height <= 960 && (best == null || s.width > best.width)) {
                            best = s;
                        }
                    }
                }
                if (best != null) {
                    p.setPreviewSize(best.width, best.height);
                }
            } catch (Exception ignored) {
            }
            camera.setParameters(p);
            camera.setPreviewDisplay(preview.getHolder());
            try {
                camera.setDisplayOrientation(90);
            } catch (Exception ignored) {
            }
            camera.setPreviewCallback(this);
            camera.startPreview();
        } catch (Exception e) {
            stopCamera();
        }
    }

    private void stopCamera() {
        if (camera != null) {
            try {
                camera.setPreviewCallback(null);
                camera.stopPreview();
            } catch (Exception ignored) {
            }
            try {
                camera.release();
            } catch (Exception ignored) {
            }
            camera = null;
        }
    }

    @Override
    public void surfaceCreated(SurfaceHolder holder) {
        startCamera();
    }

    @Override
    public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
    }

    @Override
    public void surfaceDestroyed(SurfaceHolder holder) {
        stopCamera();
    }

    private static byte[] rotateYRight(byte[] data, int width, int height) {
        byte[] out = new byte[width * height];
        int k = 0;
        for (int x = 0; x < width; x++) {
            for (int y = height - 1; y >= 0; y--) {
                out[k++] = data[y * width + x];
            }
        }
        return out;
    }

    private static byte[] rotateYLeft(byte[] data, int width, int height) {
        byte[] out = new byte[width * height];
        int k = 0;
        for (int x = width - 1; x >= 0; x--) {
            for (int y = 0; y < height; y++) {
                out[k++] = data[y * width + x];
            }
        }
        return out;
    }

    private String tryDecode(byte[] yData, int dw, int dh) {
        try {
            PlanarYUVLuminanceSource source = new PlanarYUVLuminanceSource(yData, dw, dh, 0, 0, dw, dh, false);
            BinaryBitmap bitmap = new BinaryBitmap(new HybridBinarizer(source));
            Result result = reader.decodeWithState(bitmap);
            if (result != null && result.getText() != null && result.getText().length() > 0) {
                return result.getText();
            }
        } catch (Exception ignored) {
        }
        return null;
    }

    @Override
    public void onPreviewFrame(byte[] data, Camera cam) {
        if (finished || decoding || data == null || cam == null) {
            return;
        }
        long now = System.currentTimeMillis();
        if (now - lastDecodeAt < 220) {
            return;
        }
        lastDecodeAt = now;
        decoding = true;
        try {
            Camera.Size sz = null;
            try {
                sz = cam.getParameters().getPreviewSize();
            } catch (Exception ignored) {
            }
            if (sz == null) {
                return;
            }
            int w = sz.width;
            int h = sz.height;
            String hit = tryDecode(rotateYRight(data, w, h), h, w);
            if (hit == null) {
                hit = tryDecode(rotateYLeft(data, w, h), h, w);
            }
            if (hit == null) {
                hit = tryDecode(data, w, h);
            }
            if (hit != null) {
                final String text = hit;
                finished = true;
                mainHandler.post(new Runnable() {
                    @Override
                    public void run() {
                        Intent out = new Intent();
                        out.putExtra("text", text);
                        setResult(RESULT_OK, out);
                        finish();
                    }
                });
            }
        } catch (Exception ignored) {
        } finally {
            decoding = false;
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        stopCamera();
    }

    @Override
    protected void onResume() {
        super.onResume();
        try {
            if (preview != null && preview.getHolder() != null && preview.getHolder().getSurface() != null
                    && preview.getHolder().getSurface().isValid()) {
                startCamera();
            }
        } catch (Exception ignored) {
        }
    }

    @Override
    protected void onDestroy() {
        stopCamera();
        super.onDestroy();
    }
}
