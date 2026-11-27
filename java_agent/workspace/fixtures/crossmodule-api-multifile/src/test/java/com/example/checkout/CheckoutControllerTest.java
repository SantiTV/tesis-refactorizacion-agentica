package com.example.checkout;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class CheckoutControllerTest {

    private static final double EPS = 1e-9;

    @Test
    public void checkoutAppliesDiscountAndTax() {
        CheckoutController controller = new CheckoutController(0.10);
        // quantity 5 -> solo discountRate 0.10; gross 500; discounted 450; con tax 495.0
        double total = controller.checkout("SKU-1", 5, 100.0);
        assertEquals(495.0, total, EPS);
    }

    @Test
    public void checkoutAppliesTierDiscountForMidQuantity() {
        CheckoutController controller = new CheckoutController(0.10);
        // quantity 10 -> discountRate 0.10 - 0.02 extra = 0.12; gross 1000; discounted 880; tax 968.0
        double total = controller.checkout("SKU-2", 10, 100.0);
        assertEquals(968.0, total, EPS);
    }

    @Test
    public void checkoutExemptSkipsTax() {
        CheckoutController controller = new CheckoutController(0.10);
        // exento, discountRate 0 -> discounted = gross = 200; sin tax = 200.0
        double total = controller.checkoutExempt("SKU-3", 2, 100.0);
        assertEquals(200.0, total, EPS);
    }

    @Test
    public void checkoutAppliesHighVolumeTier() {
        CheckoutController controller = new CheckoutController(0.0);
        // quantity 100 -> discountRate 0.10 - 0.05 extra = 0.15; gross 10000; discounted 8500; sin tax (0) = 8500.0
        double total = controller.checkout("SKU-4", 100, 100.0);
        assertEquals(8500.0, total, EPS);
    }
}
