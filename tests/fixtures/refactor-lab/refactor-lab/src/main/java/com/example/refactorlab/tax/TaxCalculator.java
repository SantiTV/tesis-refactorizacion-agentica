package com.example.refactorlab.tax;

import java.util.Locale;

/**
 * Calcula el impuesto de una venta.
 *
 * Paises soportados: ES (21%), DE (19%) y US (tasa segun estado: CA 7.25%, NY 4%, TX 6.25%, otros 0%).
 * En ES y DE el envio tributa; en US no. Un cliente profesional con certificado de exencion no paga impuesto.
 */
public class TaxCalculator {

    public double calculateTax(double netAmount, double shippingAmount, double handlingFee,
                               double discountAmount, String countryCode, String regionCode,
                               boolean businessCustomer, boolean exemptionCertificate) {
        if (netAmount < 0 || shippingAmount < 0 || handlingFee < 0 || discountAmount < 0) {
            throw new IllegalArgumentException("amounts must not be negative");
        }
        if (discountAmount > netAmount) {
            throw new IllegalArgumentException("discount must not exceed net amount");
        }
        if (countryCode == null || countryCode.trim().isEmpty()) {
            throw new IllegalArgumentException("countryCode is required");
        }

        String country = countryCode.trim().toUpperCase(Locale.ROOT);
        double rate;
        boolean shippingTaxable;
        if ("ES".equals(country)) {
            rate = 0.21;
            shippingTaxable = true;
        } else if ("DE".equals(country)) {
            rate = 0.19;
            shippingTaxable = true;
        } else if ("US".equals(country)) {
            rate = usStateRate(regionCode);
            shippingTaxable = false;
        } else {
            throw new IllegalArgumentException("unsupported country: " + countryCode);
        }

        if (businessCustomer && exemptionCertificate) {
            return 0.0;
        }

        double taxable = netAmount - discountAmount + handlingFee;
        if (shippingTaxable) {
            taxable += shippingAmount;
        }
        return Math.round(taxable * rate * 100.0) / 100.0;
    }

    private double usStateRate(String regionCode) {
        if (regionCode == null) {
            return 0.0;
        }
        switch (regionCode.trim().toUpperCase(Locale.ROOT)) {
            case "CA":
                return 0.0725;
            case "NY":
                return 0.04;
            case "TX":
                return 0.0625;
            default:
                return 0.0;
        }
    }
}
