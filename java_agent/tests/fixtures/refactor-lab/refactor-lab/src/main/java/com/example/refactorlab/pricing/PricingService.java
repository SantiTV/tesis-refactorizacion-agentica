package com.example.refactorlab.pricing;

/**
 * Calcula el precio final de un pedido.
 *
 * Reglas (deterministas):
 *  1. Descuento por volumen: >=100 uds 15%, >=50 uds 10%, >=10 uds 5%.
 *  2. Descuento por tipo de cliente: VIP 10% (y -5.00 si compra >=50 uds), BUSINESS 5%, REGULAR 0%.
 *  3. Cupon opcional: WELCOME10 (10%) o FLAT20 (-20.00, minimo 0).
 *  4. Envio segun region y urgencia; LOCAL estandar es gratis si el total es >= 50.00.
 *  5. Resultado redondeado a 2 decimales.
 */
public class PricingService {

    public double calculateFinalPrice(String customerType, int quantity, double unitPrice,
                                      boolean express, String region, String coupon) {
        if (customerType == null || region == null) {
            throw new IllegalArgumentException("customerType and region are required");
        }
        if (quantity <= 0) {
            throw new IllegalArgumentException("quantity must be positive");
        }
        if (unitPrice < 0) {
            throw new IllegalArgumentException("unitPrice must not be negative");
        }

        double total = quantity * unitPrice;

        if (quantity >= 100) {
            total = total * 0.85;
        } else if (quantity >= 50) {
            total = total * 0.90;
        } else if (quantity >= 10) {
            total = total * 0.95;
        }

        if (customerType.equals("VIP")) {
            total = total * 0.90;
            if (quantity >= 50) {
                total = Math.max(0.0, total - 5.0);
            }
        } else if (customerType.equals("BUSINESS")) {
            total = total * 0.95;
        } else if (!customerType.equals("REGULAR")) {
            throw new IllegalArgumentException("unknown customer type: " + customerType);
        }

        if (coupon != null && !coupon.isEmpty()) {
            if (coupon.equals("WELCOME10")) {
                total = total * 0.90;
            } else if (coupon.equals("FLAT20")) {
                total = total - 20.0;
                if (total < 0) {
                    total = 0.0;
                }
            } else {
                throw new IllegalArgumentException("invalid coupon: " + coupon);
            }
        }

        double shipping;
        if (region.equals("LOCAL")) {
            if (express) {
                shipping = 8.0;
            } else if (total >= 50.0) {
                shipping = 0.0;
            } else {
                shipping = 4.0;
            }
        } else if (region.equals("EUROPE")) {
            shipping = express ? 25.0 : 15.0;
        } else if (region.equals("INTERNATIONAL")) {
            shipping = express ? 50.0 : 30.0;
        } else {
            throw new IllegalArgumentException("unknown region: " + region);
        }

        return Math.round((total + shipping) * 100.0) / 100.0;
    }
}
