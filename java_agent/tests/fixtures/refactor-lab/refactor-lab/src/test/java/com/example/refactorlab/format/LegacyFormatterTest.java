package com.example.refactorlab.format;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class LegacyFormatterTest {

    private final LegacyFormatter formatter = new LegacyFormatter();

    @ParameterizedTest
    @CsvSource({
        "abc,42,ABC-00042",
        "' ab ',7,AB-00007",
        "x,0,X-00000",
        "x,99999,X-99999",
        "Cust,12345,CUST-12345",
        "x,10,X-00010"
    })
    void formatsCode(String prefix, int number, String expected) {
        assertEquals(expected, formatter.formatCode(prefix, number));
    }

    @Test
    void formatCodeRejectsInvalidPrefix() {
        assertThrows(IllegalArgumentException.class, () -> formatter.formatCode(null, 1));
        assertThrows(IllegalArgumentException.class, () -> formatter.formatCode("   ", 1));
        assertThrows(IllegalArgumentException.class, () -> formatter.formatCode("", 1));
    }

    @Test
    void formatCodeRejectsOutOfRangeNumber() {
        assertThrows(IllegalArgumentException.class, () -> formatter.formatCode("x", -1));
        assertThrows(IllegalArgumentException.class, () -> formatter.formatCode("x", 100000));
    }

    @ParameterizedTest
    @CsvSource({
        "hello,5,hello",
        "'hello world',8,hello...",
        "'  hi  ',10,hi",
        "abcdef,4,a...",
        "abcd,4,abcd",
        "abcde,4,a..."
    })
    void shortensText(String text, int max, String expected) {
        assertEquals(expected, formatter.shorten(text, max));
    }

    @Test
    void shortenNullGivesEmptyString() {
        assertEquals("", formatter.shorten(null, 10));
    }

    @Test
    void shortenRejectsTooSmallMaxLength() {
        assertThrows(IllegalArgumentException.class, () -> formatter.shorten("abc", 3));
        assertThrows(IllegalArgumentException.class, () -> formatter.shorten(null, 3));
        assertThrows(IllegalArgumentException.class, () -> formatter.shorten("abc", -1));
    }
}
