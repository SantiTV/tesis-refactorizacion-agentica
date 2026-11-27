package com.example.refactorlab.tax;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;

class TaxCalculatorTest {

    private final TaxCalculator calculator = new TaxCalculator();

    @Test
    void spainTaxesNetHandlingAndShipping() {
        assertEquals(24.15, calculator.calculateTax(100, 10, 5, 0, "ES", null, false, false), 0.001);
    }

    @Test
    void germanyTaxesNetHandlingAndShipping() {
        assertEquals(21.85, calculator.calculateTax(100, 10, 5, 0, "DE", null, false, false), 0.001);
    }

    @Test
    void usCaliforniaExcludesShippingAndAppliesDiscount() {
        assertEquals(6.89, calculator.calculateTax(100, 20, 5, 10, "US", "CA", false, false), 0.001);
    }

    @Test
    void usNewYorkRate() {
        assertEquals(8.00, calculator.calculateTax(200, 0, 0, 0, "US", "NY", false, false), 0.001);
    }

    @Test
    void usTexasRate() {
        assertEquals(6.25, calculator.calculateTax(100, 0, 0, 0, "US", "TX", false, false), 0.001);
    }

    @Test
    void usOtherOrMissingStateHasNoTax() {
        assertEquals(0.0, calculator.calculateTax(100, 0, 0, 0, "US", "FL", false, false), 0.001);
        assertEquals(0.0, calculator.calculateTax(100, 0, 0, 0, "US", null, false, false), 0.001);
    }

    @Test
    void countryAndStateAreCaseAndWhitespaceInsensitive() {
        assertEquals(24.15, calculator.calculateTax(100, 10, 5, 0, " es ", null, false, false), 0.001);
        assertEquals(6.25, calculator.calculateTax(100, 0, 0, 0, "us", " tx ", false, false), 0.001);
    }

    @Test
    void businessWithCertificateIsExempt() {
        assertEquals(0.0, calculator.calculateTax(100, 10, 5, 0, "ES", null, true, true), 0.001);
    }

    @Test
    void certificateWithoutBusinessIsNotExempt() {
        assertEquals(24.15, calculator.calculateTax(100, 10, 5, 0, "ES", null, false, true), 0.001);
    }

    @Test
    void businessWithoutCertificateIsNotExempt() {
        assertEquals(24.15, calculator.calculateTax(100, 10, 5, 0, "ES", null, true, false), 0.001);
    }

    @Test
    void discountEqualToNetLeavesOnlyHandling() {
        assertEquals(1.05, calculator.calculateTax(50, 0, 5, 50, "ES", null, false, false), 0.001);
    }

    @Test
    void zeroAmountsGiveZeroTax() {
        assertEquals(0.0, calculator.calculateTax(0, 0, 0, 0, "DE", null, false, false), 0.001);
    }

    @Test
    void rejectsNegativeAmounts() {
        assertThrows(IllegalArgumentException.class,
            () -> calculator.calculateTax(-1, 0, 0, 0, "ES", null, false, false));
        assertThrows(IllegalArgumentException.class,
            () -> calculator.calculateTax(10, -1, 0, 0, "ES", null, false, false));
        assertThrows(IllegalArgumentException.class,
            () -> calculator.calculateTax(10, 0, -1, 0, "ES", null, false, false));
        assertThrows(IllegalArgumentException.class,
            () -> calculator.calculateTax(10, 0, 0, -1, "ES", null, false, false));
    }

    @Test
    void rejectsDiscountGreaterThanNet() {
        assertThrows(IllegalArgumentException.class,
            () -> calculator.calculateTax(10, 0, 0, 10.01, "ES", null, false, false));
    }

    @Test
    void rejectsMissingOrBlankCountry() {
        assertThrows(IllegalArgumentException.class,
            () -> calculator.calculateTax(10, 0, 0, 0, null, null, false, false));
        assertThrows(IllegalArgumentException.class,
            () -> calculator.calculateTax(10, 0, 0, 0, "  ", null, false, false));
    }

    @Test
    void rejectsUnsupportedCountryEvenWhenExempt() {
        assertThrows(IllegalArgumentException.class,
            () -> calculator.calculateTax(10, 0, 0, 0, "FR", null, false, false));
        assertThrows(IllegalArgumentException.class,
            () -> calculator.calculateTax(10, 0, 0, 0, "FR", null, true, true));
    }
}
