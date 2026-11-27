package com.example.demo.validation;

import com.example.demo.model.Usuario;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class UsuarioValidatorTest {

    private final UsuarioValidator validator = new UsuarioValidator();

    @Test
    void usuarioValidoDeberiaPasar() {
        Usuario usuario = new Usuario("Ana", "ana@example.com", 25);
        assertTrue(validator.esValido(usuario));
    }

    @Test
    void usuarioMenorDeEdadDeberiaFallar() {
        Usuario usuario = new Usuario("Luis", "luis@example.com", 15);
        assertFalse(validator.esValido(usuario));
    }

    @Test
    void emailSinArrobaDeberiaFallar() {
        Usuario usuario = new Usuario("Marta", "martaexample.com", 30);
        assertFalse(validator.esValido(usuario));
    }

    @Test
    void nombreVacioDeberiaFallar() {
        Usuario usuario = new Usuario("  ", "valido@example.com", 30);
        assertFalse(validator.esValido(usuario));
    }

    @Test
    void usuarioNuloDeberiaFallar() {
        assertFalse(validator.esValido(null));
    }
}
