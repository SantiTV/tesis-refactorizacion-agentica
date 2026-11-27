package com.example.checkout;

import com.example.pricing.PricingRequest;
import com.example.pricing.PricingService;

/**
 * Call site de la API de pricing, en un paquete/modulo distinto.
 *
 * Esta clase es un consumidor directo de PricingService y PricingRequest. Su presencia
 * hace que el escenario clasifique como Cat. 4: Reescritura de API Cross-Module, porque
 * cualquier cambio en la firma publica de PricingService.quote obliga a actualizar este
 * call site en com.example.checkout.
 */
public class CheckoutController {

    private final PricingService pricingService;

    public CheckoutController(double taxRate) {
        this.pricingService = new PricingService(taxRate);
    }

    public double checkout(String sku, int quantity, double unitPrice) {
        PricingRequest request = new PricingRequest(sku, quantity);
        return pricingService.quote(request, unitPrice, 0.10, false);
    }

    public double checkoutExempt(String sku, int quantity, double unitPrice) {
        return pricingService.quote(sku, quantity, unitPrice, 0.0, true);
    }
}
