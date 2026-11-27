package com.example.refactorlab.pricing;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class PricingServiceTest {

    private final PricingService service = new PricingService();

    @ParameterizedTest(name = "{0} qty={1} price={2} express={3} region={4} coupon={5} -> {6}")
    @CsvSource({
        // volumen (limites 9/10, 49/50, 99/100)
        "REGULAR,1,10.0,false,LOCAL,,14.00",
        "REGULAR,5,20.0,false,LOCAL,,100.00",
        "REGULAR,9,10.0,false,LOCAL,,90.00",
        "REGULAR,10,10.0,false,LOCAL,,95.00",
        "REGULAR,49,10.0,false,LOCAL,,465.50",
        "REGULAR,50,10.0,false,LOCAL,,450.00",
        "REGULAR,99,10.0,false,LOCAL,,891.00",
        "REGULAR,100,10.0,false,LOCAL,,850.00",
        // tipo de cliente
        "VIP,1,100.0,false,LOCAL,,90.00",
        "VIP,49,10.0,false,LOCAL,,418.95",
        "VIP,50,10.0,false,LOCAL,,400.00",
        "VIP,50,0.0,false,LOCAL,,4.00",
        "BUSINESS,2,100.0,false,LOCAL,,190.00",
        // cupones
        "REGULAR,1,100.0,false,LOCAL,WELCOME10,90.00",
        "REGULAR,1,100.0,false,LOCAL,FLAT20,80.00",
        "REGULAR,1,10.0,false,LOCAL,FLAT20,4.00",
        "VIP,1,100.0,false,LOCAL,WELCOME10,81.00",
        "REGULAR,1,10.0,false,LOCAL,'',14.00",
        // envio
        "REGULAR,1,49.99,false,LOCAL,,53.99",
        "REGULAR,1,50.0,false,LOCAL,,50.00",
        "REGULAR,1,100.0,true,LOCAL,,108.00",
        "REGULAR,1,100.0,false,EUROPE,,115.00",
        "REGULAR,1,100.0,true,EUROPE,,125.00",
        "REGULAR,1,100.0,false,INTERNATIONAL,,130.00",
        "REGULAR,1,100.0,true,INTERNATIONAL,,150.00",
        // redondeo y combinaciones
        "REGULAR,3,3.33,false,LOCAL,,13.99",
        "REGULAR,1,33.333,false,EUROPE,,48.33",
        "BUSINESS,100,10.0,true,INTERNATIONAL,WELCOME10,776.75"
    })
    void calculatesFinalPrice(String type, int qty, double price, boolean express,
                              String region, String coupon, double expected) {
        assertEquals(expected, service.calculateFinalPrice(type, qty, price, express, region, coupon), 0.001);
    }

    @Test
    void nullCouponMeansNoCoupon() {
        assertEquals(14.00, service.calculateFinalPrice("REGULAR", 1, 10.0, false, "LOCAL", null), 0.001);
    }

    @Test
    void rejectsNullCustomerType() {
        assertThrows(IllegalArgumentException.class,
            () -> service.calculateFinalPrice(null, 1, 10.0, false, "LOCAL", null));
    }

    @Test
    void rejectsNullRegion() {
        assertThrows(IllegalArgumentException.class,
            () -> service.calculateFinalPrice("REGULAR", 1, 10.0, false, null, null));
    }

    @ParameterizedTest
    @CsvSource({"0", "-1", "-100"})
    void rejectsNonPositiveQuantity(int quantity) {
        assertThrows(IllegalArgumentException.class,
            () -> service.calculateFinalPrice("REGULAR", quantity, 10.0, false, "LOCAL", null));
    }

    @Test
    void rejectsNegativeUnitPrice() {
        assertThrows(IllegalArgumentException.class,
            () -> service.calculateFinalPrice("REGULAR", 1, -0.01, false, "LOCAL", null));
    }

    @ParameterizedTest
    @CsvSource({"vip", "GOLD", "''"})
    void rejectsUnknownCustomerType(String type) {
        assertThrows(IllegalArgumentException.class,
            () -> service.calculateFinalPrice(type, 1, 10.0, false, "LOCAL", null));
    }

    @Test
    void rejectsInvalidCoupon() {
        assertThrows(IllegalArgumentException.class,
            () -> service.calculateFinalPrice("REGULAR", 1, 10.0, false, "LOCAL", "BOGUS"));
    }

    @Test
    void rejectsUnknownRegion() {
        assertThrows(IllegalArgumentException.class,
            () -> service.calculateFinalPrice("REGULAR", 1, 10.0, false, "MARS", null));
    }
}
