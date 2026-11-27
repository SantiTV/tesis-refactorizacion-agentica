package com.example.refactorlab.discount;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class DiscountPolicyTest {

    private final DiscountPolicy policy = new DiscountPolicy();

    @ParameterizedTest(name = "age={0} total={1} years={2} news={3} first={4} holiday={5} -> {6}")
    @CsvSource({
        // edad: limites 25/26 y 64/65
        "25,100.0,3,false,false,false,0.15",
        "26,100.0,3,false,false,false,0.0",
        "64,100.0,3,false,false,false,0.0",
        "65,100.0,3,false,false,false,0.15",
        "0,100.0,3,false,false,false,0.15",
        "90,100.0,3,false,false,false,0.15",
        // total minimo
        "70,100.0,3,false,false,false,0.15",
        "70,99.99,3,false,false,false,0.0",
        // fidelidad o newsletter
        "70,100.0,2,false,false,false,0.0",
        "70,100.0,2,true,false,false,0.15",
        "70,100.0,0,true,false,false,0.15",
        "70,100.0,3,true,false,false,0.15",
        // primer pedido + fiestas bloquea el descuento especial
        "70,100.0,3,false,true,true,0.05",
        "70,100.0,3,false,true,false,0.15",
        "70,100.0,3,false,false,true,0.15",
        "70,600.0,3,false,true,true,0.10",
        // descuentos alternativos
        "40,500.0,0,false,false,false,0.10",
        "40,499.99,0,false,false,false,0.0",
        "40,50.0,0,false,true,false,0.05",
        "40,500.0,0,false,true,false,0.10",
        "40,50.0,0,true,false,true,0.0",
        "40,0.0,0,false,false,false,0.0"
    })
    void calculatesDiscountRate(int age, double total, int years, boolean newsletter,
                                boolean firstOrder, boolean holiday, double expected) {
        assertEquals(expected, policy.calculateDiscountRate(age, total, years, newsletter, firstOrder, holiday), 1e-9);
    }

    @Test
    void rejectsNegativeAge() {
        assertThrows(IllegalArgumentException.class,
            () -> policy.calculateDiscountRate(-1, 100.0, 3, false, false, false));
    }

    @Test
    void rejectsNegativeOrderTotal() {
        assertThrows(IllegalArgumentException.class,
            () -> policy.calculateDiscountRate(30, -0.01, 3, false, false, false));
    }

    @Test
    void rejectsNegativeLoyaltyYears() {
        assertThrows(IllegalArgumentException.class,
            () -> policy.calculateDiscountRate(30, 100.0, -1, false, false, false));
    }
}
