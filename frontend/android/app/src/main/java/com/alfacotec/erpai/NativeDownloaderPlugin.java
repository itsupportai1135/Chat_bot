package com.alfacotec.erpai;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import android.widget.Toast;
import androidx.core.content.FileProvider;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;

@CapacitorPlugin(name = "NativeDownloader")
public class NativeDownloaderPlugin extends Plugin {

    @PluginMethod
    public void saveFile(PluginCall call) {
        String rawName = call.getString("filename", "erp_export.xlsx");
        String mimeType = call.getString(
            "mimeType",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        );
        String base64Data = call.getString("base64Data", "");
        if (base64Data == null || base64Data.isEmpty()) {
            call.reject("Missing file data");
            return;
        }

        String safeName = new File(rawName != null && !rawName.trim().isEmpty() ? rawName.trim() : "erp_export.xlsx").getName();
        byte[] bytes;
        try {
            bytes = Base64.decode(base64Data, Base64.DEFAULT);
        } catch (IllegalArgumentException ex) {
            call.reject("Invalid base64 payload: " + ex.getMessage());
            return;
        }

        try {
            Uri savedUri = null;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                ContentResolver resolver = getContext().getContentResolver();
                ContentValues values = new ContentValues();
                values.put(MediaStore.Downloads.DISPLAY_NAME, safeName);
                values.put(MediaStore.Downloads.MIME_TYPE, mimeType);
                values.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
                savedUri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                if (savedUri == null) {
                    throw new IllegalStateException("Unable to create Downloads entry");
                }
                try (OutputStream out = resolver.openOutputStream(savedUri)) {
                    if (out == null) throw new IllegalStateException("Cannot open output stream");
                    out.write(bytes);
                    out.flush();
                }
            } else {
                File dir = getContext().getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
                if (dir == null) {
                    dir = new File(getContext().getCacheDir(), "downloads");
                }
                if (!dir.exists()) {
                    dir.mkdirs();
                }
                File outFile = new File(dir, safeName);
                try (FileOutputStream fos = new FileOutputStream(outFile)) {
                    fos.write(bytes);
                    fos.flush();
                }
                savedUri = FileProvider.getUriForFile(
                    getContext(),
                    getContext().getPackageName() + ".fileprovider",
                    outFile
                );
            }

            final Uri openUri = savedUri;
            if (getActivity() != null) {
                getActivity().runOnUiThread(() -> {
                    Toast.makeText(getContext(), "Saved " + safeName + " to Downloads", Toast.LENGTH_LONG).show();
                    try {
                        Intent viewIntent = new Intent(Intent.ACTION_VIEW);
                        viewIntent.setDataAndType(openUri, mimeType);
                        viewIntent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
                        if (viewIntent.resolveActivity(getContext().getPackageManager()) != null) {
                            getContext().startActivity(viewIntent);
                        }
                    } catch (Exception ignored) {
                        // File is saved safely in Downloads even if no Excel viewer is installed
                    }
                });
            }

            JSObject res = new JSObject();
            res.put("saved", true);
            res.put("filename", safeName);
            res.put("uri", savedUri != null ? savedUri.toString() : "");
            call.resolve(res);
        } catch (Exception ex) {
            call.reject("Download failed: " + ex.getMessage());
        }
    }
}
