import pytest

from java_agent.core.analysis import java_ast
from java_agent.core.analysis.java_ast import analyze_source, compute_lcom4, public_signatures


def _type(source: str, name: str):
    analysis = analyze_source(source)
    return next(info for info in analysis.types if info.qualified_name.endswith(name))


def test_public_signatures_include_modifiers_types_and_throws_but_not_parameter_names():
    source = """
package com.acme;

import java.util.*;

public class Service<T> extends Base implements Runnable, Comparable<Service<T>> {
    public static <K> Map<K, List<T>> group(List<K> keys, T... items) throws java.io.IOException, RuntimeException { return null; }
    protected final int size(int[] values) { return 0; }
    public Service(String name, int retries) { }
    void packagePrivate() { }
    private void hidden() { }
}
"""
    assert public_signatures(source) == [
        "public class com.acme.Service extends Base implements Runnable,Comparable<Service<T>>",
        "public static <K> com.acme.Service#group(List<K>,T...): Map<K,List<T>> "
        "throws java.io.IOException,RuntimeException",
        "protected final com.acme.Service#size(int[]): int",
        "public com.acme.Service#<init>(String,int)",
    ]


def test_interface_members_are_implicitly_public_and_private_ones_are_ignored():
    source = """
package p;
public interface Repo extends Closeable, AutoCloseable {
    String find(long id);
    default void touch() { }
    private void helper() { }
}
"""
    assert public_signatures(source) == [
        "public interface p.Repo extends Closeable,AutoCloseable",
        "p.Repo#find(long): String",
        "default p.Repo#touch(): void",
    ]
    info = _type(source, "Repo")
    assert info.is_abstract is True
    assert info.interfaces == ("Closeable", "AutoCloseable")


def test_inheritance_is_extracted_and_nested_types_use_dotted_names():
    source = """
package p;
public abstract class Shape extends Figure implements Drawable {
    public static class Circle extends Shape { public void draw() { } }
}
"""
    analysis = analyze_source(source)
    names = [info.qualified_name for info in analysis.types]
    assert names == ["p.Shape", "p.Shape.Circle"]
    shape, circle = analysis.types
    assert shape.superclass == "Figure"
    assert shape.interfaces == ("Drawable",)
    assert shape.is_abstract is True
    assert circle.superclass == "Shape"
    assert "public p.Shape.Circle#draw(): void" in circle.member_signatures


def test_package_private_types_are_not_public_signatures_but_their_public_members_are():
    source = """
package p;
class Hidden { public void m() { } }
public class Open { }
"""
    assert public_signatures(source) == [
        "public p.Hidden#m(): void",
        "public class p.Open",
    ]
    assert [info.visibility for info in analyze_source(source).types] == ["package", "public"]


def test_public_mutable_fields_exclude_final_and_non_public_fields():
    source = """
package p;
public class Config {
    public int retries;
    public static final int MAX = 3;
    private int hidden;
    public String a, b;
}
"""
    info = _type(source, "Config")
    assert info.public_mutable_fields == ("p.Config#retries", "p.Config#a", "p.Config#b")


def test_lcom4_is_one_for_cohesive_class_and_counts_disjoint_groups():
    cohesive = """
class Counter {
    private int count;
    void inc() { count++; }
    int get() { return count; }
}
"""
    split = """
class Mixed {
    private int a;
    private int b;
    void useA() { a = a + 1; }
    int readA() { return a; }
    void useB() { b = b + 1; }
    int readB() { return b; }
}
"""
    assert compute_lcom4(cohesive) == {"Counter": 1}
    assert compute_lcom4(split) == {"Mixed": 2}


def test_lcom4_links_methods_through_internal_calls():
    source = """
class Linked {
    private int a;
    private int b;
    void first() { a = 1; helper(); }
    void helper() { this.second(); }
    void second() { b = 2; }
}
"""
    assert compute_lcom4(source) == {"Linked": 1}


def test_lcom4_ignores_shadowed_names_but_counts_this_access():
    shadowed = """
class Shadow {
    private int value;
    private int other;
    void one(int value) { value = value + 1; }
    void two() { other = 1; }
}
"""
    with_this = """
class ThisAccess {
    private int value;
    void one(int value) { this.value = value; }
    int two() { return this.value; }
}
"""
    # 'one' solo toca su parámetro: queda aislado de 'two'.
    assert compute_lcom4(shadowed) == {"Shadow": 2}
    assert compute_lcom4(with_this) == {"ThisAccess": 1}


def test_static_and_abstract_methods_do_not_participate_in_lcom4():
    source = """
abstract class OnlyStatic {
    private int x;
    static int util() { return 1; }
    abstract void todo();
}
"""
    assert compute_lcom4(source) == {"OnlyStatic": None}


def test_beans_are_excluded_from_lcom4():
    bean = """
public class Person {
    private String name;
    private int age;
    public Person(String name, int age) { this.name = name; this.age = age; }
    public String getName() { return name; }
    public void setName(String name) { this.name = name; }
    public int getAge() { return age; }
    public void setAge(int age) { this.age = age; }
}
"""
    info = _type(bean, "Person")
    assert info.is_bean is True
    assert info.lcom4 is None


def test_class_with_behavior_is_not_a_bean_and_gets_lcom4():
    source = """
public class Node {
    private String name;
    private java.util.Map<String, Integer> edges = new java.util.HashMap<>();
    public void addEdge(String to, int weight) { edges.put(to, weight); }
    public String getName() { return name; }
    public void setName(String name) { this.name = name; }
}
"""
    info = _type(source, "Node")
    assert info.is_bean is False
    assert info.lcom4 == 2


def test_class_with_non_trivial_getter_is_not_a_bean():
    source = """
public class Lazy {
    private String value;
    public String getValue() {
        if (value == null) { value = "x"; }
        return value;
    }
}
"""
    assert _type(source, "Lazy").is_bean is False


def test_syntax_errors_are_reported_without_raising():
    analysis = analyze_source("public class Broken { void m( { }")
    assert analysis.has_syntax_errors is True


def test_missing_tree_sitter_reports_a_clear_error(monkeypatch):
    def unavailable():
        raise java_ast.JavaAstUnavailableError("tree-sitter no instalado")

    monkeypatch.setattr(java_ast, "_load_parser", unavailable)
    with pytest.raises(java_ast.JavaAstUnavailableError, match="tree-sitter"):
        analyze_source("class A {}")
