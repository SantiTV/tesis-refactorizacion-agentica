package com.example.pricing;

/**
 * Servicio de precios. Expone la API publica consumida por otros modulos
 * (por ejemplo com.example.checkout.CheckoutController).
 *
 * El metodo {@link #quote(String, int, double, double, boolean)} recibe demasiados
 * parametros sueltos: es el punto de reescritura de API cross-module de este fixture.
 * La complejidad de la logica de descuentos queda plantada a proposito.
 */
public class PricingService {

    private final double taxRate;

    public PricingService(double taxRate) {
        this.taxRate = taxRate;
    }

    /**
     * Calcula el precio total. Los call sites viven en otro paquete (modulo checkout),
     * por lo que cualquier reescritura de esta firma es una refactorizacion cross-module.
     */
    public double quote(String sku, int quantity, double unitPrice, double discountRate, boolean taxExempt) {
        double gross = unitPrice * quantity;
        double discounted;
        if (discountRate > 0) {
            if (quantity >= 100) {
                discounted = gross * (1 - discountRate - 0.05);
            } else if (quantity >= 10) {
                discounted = gross * (1 - discountRate - 0.02);
            } else {
                discounted = gross * (1 - discountRate);
            }
        } else {
            discounted = gross;
        }
        if (discounted < 0) {
            discounted = 0;
        }
        double withTax = taxExempt ? discounted : discounted * (1 + taxRate);
        return Math.round(withTax * 100.0) / 100.0;
    }

    /**
     * Sobrecarga de conveniencia que recibe el objeto de solicitud.
     */
    public double quote(PricingRequest request, double unitPrice, double discountRate, boolean taxExempt) {
        return quote(request.getSku(), request.getQuantity(), unitPrice, discountRate, taxExempt);
    }
}
