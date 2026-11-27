package com.example.report;

/**
 * Colaborador auxiliar: una linea de reporte con descripcion y monto.
 */
public class ReportLine {

    private final String description;
    private final double amount;

    public ReportLine(String description, double amount) {
        this.description = description;
        this.amount = amount;
    }

    public String getDescription() {
        return description;
    }

    public double getAmount() {
        return amount;
    }
}
