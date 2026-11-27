package com.example.demo.validation;

import com.example.demo.model.Pedido;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class PedidoValidatorTest {

    private final PedidoValidator validator = new PedidoValidator();

    @Test
    void pedidoValidoDeberiaPasar() {
        Pedido pedido = new Pedido("comprador@example.com", 100.0);
        assertTrue(validator.esValido(pedido));
    }

    @Test
    void montoNegativoDeberiaFallar() {
        Pedido pedido = new Pedido("comprador@example.com", -5.0);
        assertFalse(validator.esValido(pedido));
    }

    @Test
    void montoCeroDeberiaFallar() {
        Pedido pedido = new Pedido("comprador@example.com", 0.0);
        assertFalse(validator.esValido(pedido));
    }

    @Test
    void emailInvalidoDeberiaFallar() {
        Pedido pedido = new Pedido("no-es-un-email", 50.0);
        assertFalse(validator.esValido(pedido));
    }

    @Test
    void pedidoNuloDeberiaFallar() {
        assertFalse(validator.esValido(null));
    }
}
