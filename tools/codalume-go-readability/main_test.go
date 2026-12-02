package main

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestInspectPhysicalDeclarationSpan(t *testing.T) {
	source := []byte(`package example

type T struct{}
//line decoy.go:400
func (T) Measure(x, y int) {
	_ = func() {
	}

	// Inside the declaration.
}

func Linked(
	x int,
)
`)
	extended, err := inspect(source, 2)
	if err != nil || extended.ParseError != nil {
		t.Fatalf("unexpected parse result: %+v, %v", extended, err)
	}
	if extended.SchemaVersion != 2 || len(extended.Functions) != 2 {
		t.Fatalf("unexpected extended report: %+v", extended)
	}
	method, external := extended.Functions[0], extended.Functions[1]
	if method.Name != "Measure" || method.Line != 5 || method.EndLine != 10 || method.Parameters != 2 {
		t.Errorf("unexpected method: %+v", method)
	}
	if external.Name != "Linked" || external.Line != 12 || external.EndLine != 14 {
		t.Errorf("unexpected external declaration: %+v", external)
	}

	legacy, err := inspect(source, 1)
	if err != nil {
		t.Fatal(err)
	}
	encoded, err := json.Marshal(legacy)
	if err != nil {
		t.Fatal(err)
	}
	if legacy.SchemaVersion != 1 || legacy.Functions[0].Parameters != 2 || strings.Contains(string(encoded), "end_line") {
		t.Errorf("legacy protocol changed: %s", encoded)
	}
}

func TestInspectSpanParseError(t *testing.T) {
	result, err := inspect([]byte("package example\nfunc Broken(\n"), 2)
	if err != nil || result.SchemaVersion != 2 || len(result.Functions) != 0 || result.ParseError == nil {
		t.Fatalf("unexpected parse error report: %+v, %v", result, err)
	}
}

func TestInspectControlFlowDepth(t *testing.T) {
	cases := map[string]struct {
		body string
		want int
	}{
		"plain block":               {"{ _ = 1 }", 0},
		"if else-if chain":          {"if true {} else if false {} else if true {} else {}", 1},
		"nested inside else":        {"if true {} else { for {} }", 2},
		"nested inside else-if":     {"if true {} else if false { for {} }", 2},
		"counted and range loops":   {"for i := 0; i < 1; i++ { for range []int{} { if true {} } }", 3},
		"switch and case":           {"switch 1 { case 1: if true {} }", 2},
		"type switch and select":    {"switch any(1).(type) { case int: select { default: if true {} } }", 3},
		"select and empty case":     {"select { default: }", 1},
		"function literal boundary": {"if true { _ = func() { for { if true {} } } }", 1},
	}
	for name, fixture := range cases {
		t.Run(name, func(t *testing.T) {
			source := "package test\nfunc Sample() {\n" + fixture.body + "\n}"
			result, err := inspect([]byte(source), 3)
			if err != nil || result.ParseError != nil || len(result.Functions) != 1 {
				t.Fatalf("invalid fixture report: %+v, %v", result, err)
			}
			depth := result.Functions[0].Nesting
			if depth == nil || *depth != fixture.want {
				t.Fatalf("unexpected nesting: %v, expected %d", depth, fixture.want)
			}
		})
	}
}
