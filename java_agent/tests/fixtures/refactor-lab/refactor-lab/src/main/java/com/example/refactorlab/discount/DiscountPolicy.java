package com.example.refactorlab.discount;

/**
 * Determina la tasa de descuento (0.0 - 1.0) de un pedido.
 *
 * Descuento especial (15%): cliente joven (<26) o senior (>=65), pedido >= 100.00,
 * fidelidad >= 3 anos o suscrito a la newsletter, salvo primer pedido en temporada de fiestas.
 * Si no aplica: pedido >= 500.00 da 10%; primer pedido da 5%; en otro caso 0%.
 */
public class DiscountPolicy {

    public double calculateDiscountRate(int age, double orderTotal, int loyaltyYears,
                                        boolean newsletterSubscriber, boolean firstOrder,
                                        boolean holidaySeason) {
        if (age < 0 || orderTotal < 0 || loyaltyYears < 0) {
            throw new IllegalArgumentException("age, orderTotal and loyaltyYears must not be negative");
        }

        if ((age >= 65 || age < 26) && orderTotal >= 100.0 && (loyaltyYears >= 3 || newsletterSubscriber) && !(firstOrder && holidaySeason)) {
            return 0.15;
        }
        if (orderTotal >= 500.0) {
            return 0.10;
        }
        if (firstOrder) {
            return 0.05;
        }
        return 0.0;
    }
}
