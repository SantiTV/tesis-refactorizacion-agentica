package com.example.shapes;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class ShapeHierarchyTest {

    private static final double EPS = 1e-9;

    @Test
    public void rectangleComputesAreaAndPerimeter() {
        Shape rectangle = new Rectangle(3.0, 4.0);
        assertEquals("rectangle", rectangle.getLabel());
        assertEquals(12.0, rectangle.area(), EPS);
        assertEquals(14.0, rectangle.perimeter(), EPS);
    }

    @Test
    public void circleComputesAreaAndPerimeter() {
        Shape circle = new Circle(2.0);
        assertEquals("circle", circle.getLabel());
        assertEquals(Math.PI * 4.0, circle.area(), EPS);
        assertEquals(2 * Math.PI * 2.0, circle.perimeter(), EPS);
    }

    @Test
    public void classifyCoversTinyCompact() {
        Shape small = new Rectangle(1.0, 2.0);
        assertEquals("tiny-compact", small.classify());
    }

    @Test
    public void classifyCoversMediumSpread() {
        // area = 1 * 40 = 40 (10 <= area < 100); perimeter = 2*(1+40) = 82 (>= 50) -> medium-spread
        Shape medium = new Rectangle(1.0, 40.0);
        assertEquals("medium-spread", medium.classify());
    }

    @Test
    public void classifyCoversLargeSpread() {
        // area = 1 * 120 = 120 (>= 100); perimeter = 2*(1+120) = 242 (>= 200) -> large-spread
        Shape large = new Rectangle(1.0, 120.0);
        assertEquals("large-spread", large.classify());
    }

    @Test
    public void circleClassificationIsConsistentWithArea() {
        Shape circle = new Circle(10.0);
        String classification = circle.classify();
        assertTrue(classification.startsWith("large"));
    }
}
