package com.example.pricing;

/**
 * Objeto de solicitud de precio. Agrupa los datos de una cotizacion.
 *
 * Forma parte de la API publica del paquete pricing y es consumido por
 * modulos externos (ver com.example.checkout).
 */
public class PricingRequest {

    private final String sku;
    private final int quantity;

    public PricingRequest(String sku, int quantity) {
        this.sku = sku;
        this.quantity = quantity;
    }

    public String getSku() {
        return sku;
    }

    public int getQuantity() {
        return quantity;
    }
}
