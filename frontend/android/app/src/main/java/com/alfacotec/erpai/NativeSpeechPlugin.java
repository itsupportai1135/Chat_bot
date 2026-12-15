package com.alfacotec.erpai;

import android.Manifest;
import android.content.Intent;
import android.os.Bundle;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import com.getcapacitor.JSObject;
import com.getcapacitor.PermissionState;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;
import java.util.ArrayList;

@CapacitorPlugin(
    name = "NativeSpeech",
    permissions = {
        @Permission(alias = "microphone", strings = { Manifest.permission.RECORD_AUDIO })
    }
)
public class NativeSpeechPlugin extends Plugin {

    private SpeechRecognizer recognizer = null;
    private boolean active = false;

    @PluginMethod
    public void isAvailable(PluginCall call) {
        boolean avail = SpeechRecognizer.isRecognitionAvailable(getContext());
        JSObject ret = new JSObject();
        ret.put("available", avail);
        call.resolve(ret);
    }

    @PluginMethod
    public void startListening(PluginCall call) {
        if (getPermissionState("microphone") != PermissionState.GRANTED) {
            requestPermissionForAlias("microphone", call, "micPermsCallback");
            return;
        }
        startRecognizer(call);
    }

    @PermissionCallback
    private void micPermsCallback(PluginCall call) {
        if (getPermissionState("microphone") == PermissionState.GRANTED) {
            startRecognizer(call);
        } else {
            JSObject err = new JSObject();
            err.put("code", SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS);
            err.put("error", "not-allowed");
            err.put("message", "Microphone permission denied. Allow Microphone in App Settings.");
            notifyListeners("speechError", err);
            call.reject("Microphone permission denied.");
        }
    }

    private void startRecognizer(PluginCall call) {
        final String lang = call.getString("lang", "en-IN");
        if (getActivity() == null) {
            call.reject("Activity unavailable");
            return;
        }

        getActivity().runOnUiThread(() -> {
            if (!SpeechRecognizer.isRecognitionAvailable(getContext())) {
                JSObject err = new JSObject();
                err.put("code", -1);
                err.put("error", "service-unavailable");
                err.put("message", "Google Speech Recognition service is not available on this device.");
                notifyListeners("speechError", err);
                call.reject("Speech recognition unavailable on device.");
                return;
            }

            destroyRecognizerInternal();
            active = true;

            try {
                recognizer = SpeechRecognizer.createSpeechRecognizer(getContext());
                recognizer.setRecognitionListener(new RecognitionListener() {
                    @Override
                    public void onReadyForSpeech(Bundle params) {
                        JSObject data = new JSObject();
                        data.put("ready", true);
                        notifyListeners("speechReady", data);
                    }

                    @Override
                    public void onBeginningOfSpeech() {}

                    @Override
                    public void onRmsChanged(float rmsdB) {}

                    @Override
                    public void onBufferReceived(byte[] buffer) {}

                    @Override
                    public void onEndOfSpeech() {
                        notifyListeners("speechEnd", new JSObject());
                    }

                    @Override
                    public void onError(int error) {
                        if (!active) return;
                        String errKey = mapErrorKey(error);
                        JSObject data = new JSObject();
                        data.put("code", error);
                        data.put("error", errKey);
                        data.put("message", mapErrorMessage(error));
                        notifyListeners("speechError", data);
                    }

                    @Override
                    public void onResults(Bundle results) {
                        if (!active) return;
                        ArrayList<String> matches = results != null
                            ? results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                            : null;
                        String text = (matches != null && !matches.isEmpty()) ? matches.get(0) : "";
                        JSObject data = new JSObject();
                        data.put("text", text != null ? text.trim() : "");
                        notifyListeners("speechResult", data);
                    }

                    @Override
                    public void onPartialResults(Bundle partialResults) {
                        if (!active) return;
                        ArrayList<String> matches = partialResults != null
                            ? partialResults.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                            : null;
                        String text = (matches != null && !matches.isEmpty()) ? matches.get(0) : "";
                        if (text != null && !text.trim().isEmpty()) {
                            JSObject data = new JSObject();
                            data.put("text", text.trim());
                            notifyListeners("speechPartial", data);
                        }
                    }

                    @Override
                    public void onEvent(int eventType, Bundle params) {}
                });

                Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, lang);
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, lang);
                intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
                intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1);
                intent.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 1800L);
                intent.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 1500L);

                recognizer.startListening(intent);
                call.resolve();
            } catch (Exception ex) {
                destroyRecognizerInternal();
                call.reject("Failed to start speech recognizer: " + ex.getMessage());
            }
        });
    }

    @PluginMethod
    public void stopListening(PluginCall call) {
        active = false;
        if (getActivity() != null) {
            getActivity().runOnUiThread(this::destroyRecognizerInternal);
        }
        call.resolve();
    }

    @Override
    protected void handleOnDestroy() {
        active = false;
        destroyRecognizerInternal();
        super.handleOnDestroy();
    }

    private void destroyRecognizerInternal() {
        if (recognizer != null) {
            try {
                recognizer.cancel();
            } catch (Exception ignored) {}
            try {
                recognizer.destroy();
            } catch (Exception ignored) {}
            recognizer = null;
        }
    }

    private static String mapErrorKey(int code) {
        switch (code) {
            case SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS:
                return "not-allowed";
            case SpeechRecognizer.ERROR_NO_MATCH:
            case SpeechRecognizer.ERROR_SPEECH_TIMEOUT:
                return "no-speech";
            case SpeechRecognizer.ERROR_NETWORK:
            case SpeechRecognizer.ERROR_NETWORK_TIMEOUT:
                return "network";
            case SpeechRecognizer.ERROR_RECOGNIZER_BUSY:
                return "busy";
            case SpeechRecognizer.ERROR_AUDIO:
                return "audio-capture";
            default:
                return "speech-error-" + code;
        }
    }

    private static String mapErrorMessage(int code) {
        switch (code) {
            case SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS:
                return "Microphone permission denied. Please enable Microphone in Android settings.";
            case SpeechRecognizer.ERROR_NO_MATCH:
            case SpeechRecognizer.ERROR_SPEECH_TIMEOUT:
                return "No speech detected.";
            case SpeechRecognizer.ERROR_NETWORK:
            case SpeechRecognizer.ERROR_NETWORK_TIMEOUT:
                return "Voice recognition network error.";
            default:
                return "Voice error (" + code + ")";
        }
    }
}
