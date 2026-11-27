package com.example.refactorlab.format;

import java.util.Locale;

/**
 * Formatea codigos y textos cortos.
 *
 * formatCode("abc", 42) -> "ABC-00042"; shorten("hello world", 8) -> "hello...".
 */
public class LegacyFormatter {

    public String formatCode(String a, int b) {
        return fmt(a, b);
    }

    private String fmt(String a, int b) {
        if (a == null || a.trim().isEmpty()) {
            throw new IllegalArgumentException("prefix is required");
        }
        if (b < 0 || b > 99999) {
            throw new IllegalArgumentException("number out of range");
        }
        String t = a.trim().toUpperCase(Locale.ROOT);
        String z = String.valueOf(b);
        StringBuilder sb = new StringBuilder(t);
        sb.append('-');
        for (int i = z.length(); i < 5; i++) {
            sb.append('0');
        }
        sb.append(z);
        return sb.toString();
    }

    public String shorten(String s, int n) {
        if (n < 4) {
            throw new IllegalArgumentException("max length must be at least 4");
        }
        if (s == null) {
            return "";
        }
        String x = s.trim();
        if (x.length() <= n) {
            return x;
        }
        String y = x.substring(0, n - 3);
        return y + "...";
    }
}
