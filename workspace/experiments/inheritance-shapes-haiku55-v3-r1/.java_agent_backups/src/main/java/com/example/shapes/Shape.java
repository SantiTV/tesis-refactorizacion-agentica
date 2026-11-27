package com.example.shapes;

/**
 * Clase base abstracta de la jerarquia de figuras.
 *
 * Define el contrato de area y perimetro, mas una clasificacion textual
 * con complejidad plantada a proposito en {@link #classify()}.
 */
public abstract class Shape {

    private final String label;

    protected Shape(String label) {
        this.label = label;
    }

    public String getLabel() {
        return label;
    }

    public abstract double area();

    public abstract double perimeter();

    /**
     * Devuelve una clasificacion textual segun area y perimetro.
     * La cadena de condicionales anidados eleva la complejidad cognitiva
     * y ciclomatica de la clase base, dejando margen para el refactor.
     */
    public String classify() {
        double a = area();
        double p = perimeter();
        if (a <= 0) {
            return "degenerate";
        } else {
            if (a < 10) {
                if (p < 15) {
                    return "tiny-compact";
                } else {
                    return "tiny-spread";
                }
            } else {
                if (a < 100) {
                    if (p < 50) {
                        return "medium-compact";
                    } else {
                        return "medium-spread";
                    }
                } else {
                    if (p < 200) {
                        return "large-compact";
                    } else {
                        return "large-spread";
                    }
                }
            }
        }
    }
}
