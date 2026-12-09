package app.geowatch;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

import org.json.JSONObject;

/** Tiny HTTP client for the GeoWatch server (no libraries needed). Call off the main thread. */
final class Api {
    static final class HttpError extends IOException {
        final int code;
        HttpError(int code, String msg) { super(msg); this.code = code; }
    }

    static JSONObject get(String server, String code, String path, int timeoutMs) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(server + path).openConnection();
        try {
            c.setConnectTimeout(timeoutMs);
            c.setReadTimeout(timeoutMs);
            c.setRequestProperty("Accept", "application/json");
            if (code != null && !code.isEmpty()) c.setRequestProperty("X-GeoWatch-Key", code);
            int status = c.getResponseCode();
            InputStream in = status < 400 ? c.getInputStream() : c.getErrorStream();
            String body = in == null ? "" : read(in);
            if (status >= 400) throw new HttpError(status, body);
            try { return new JSONObject(body); }
            catch (Exception e) { throw new IOException("This address answered, but it is not a GeoWatch server."); }
        } finally {
            c.disconnect();
        }
    }

    private static String read(InputStream in) throws IOException {
        try (InputStream s = in; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = s.read(buf)) > 0) out.write(buf, 0, n);
            return out.toString(StandardCharsets.UTF_8.name());
        }
    }

    /** Plain-language reason for a failed connection. */
    static String explain(Exception e) {
        if (e instanceof HttpError) {
            int code = ((HttpError) e).code;
            if (code == 401) return "Wrong or missing access code.";
            return "The server answered with error " + code + ".";
        }
        String m = String.valueOf(e.getMessage());
        if (e instanceof java.net.SocketTimeoutException)
            return "The server did not answer in time. Is the computer on, and is the phone on the same Wi-Fi?";
        if (e instanceof java.net.ConnectException || m.contains("ECONNREFUSED") || m.contains("Failed to connect"))
            return "Nothing is answering at this address. Start GeoWatch on the computer with \"geowatch serve --lan\".";
        if (e instanceof java.net.UnknownHostException) return "This address could not be found. Check it for typos.";
        if (e instanceof java.net.MalformedURLException) return "That is not a valid address.";
        return m;
    }
}
