package com.example.demo.validation;

import com.example.demo.model.Usuario;

public class UsuarioValidator {

    public boolean esValido(Usuario usuario) {
        if (usuario == null) {
            return false;
        }
        if (usuario.getNombre() == null || usuario.getNombre().trim().isEmpty()) {
            return false;
        }
        // Validación de email duplicada (ver también OrderValidator.esEmailValido)
        String email = usuario.getEmail();
        if (email == null || email.trim().isEmpty()) {
            return false;
        }
        if (!email.contains("@") || !email.contains(".")) {
            return false;
        }
        if (email.startsWith("@") || email.endsWith("@")) {
            return false;
        }
        return usuario.getEdad() >= 18;
    }
}
