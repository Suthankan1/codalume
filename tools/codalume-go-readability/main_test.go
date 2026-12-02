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
	extended, err := inspect(source, true)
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

	legacy, err := inspect(source, false)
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
	result, err := inspect([]byte("package example\nfunc Broken(\n"), true)
	if err != nil || result.SchemaVersion != 2 || len(result.Functions) != 0 || result.ParseError == nil {
		t.Fatalf("unexpected parse error report: %+v, %v", result, err)
	}
}
