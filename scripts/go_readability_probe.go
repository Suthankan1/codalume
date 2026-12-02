// Probe the Go standard parser on source bytes from stdin.
package main

import (
	"encoding/json"
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"io"
	"os"
)

const maxSourceBytes = 8 * 1024 * 1024

type function struct {
	Name       string `json:"name"`
	Line       int    `json:"line"`
	Column     int    `json:"column"`
	Parameters int    `json:"parameters"`
}

func main() {
	source, err := io.ReadAll(io.LimitReader(os.Stdin, maxSourceBytes+1))
	if err != nil || len(source) > maxSourceBytes {
		fmt.Fprintln(os.Stderr, "Could not read a Go snapshot within 8 MiB.")
		os.Exit(2)
	}

	files := token.NewFileSet()
	syntax, err := parser.ParseFile(files, "stdin.go", source, parser.SkipObjectResolution)
	if err != nil {
		fmt.Fprintln(os.Stderr, "The Go parser rejected the snapshot.")
		os.Exit(2)
	}

	functions := make([]function, 0)
	for _, declaration := range syntax.Decls {
		declared, ok := declaration.(*ast.FuncDecl)
		if !ok {
			continue
		}
		count := 0
		for _, parameter := range declared.Type.Params.List {
			count += max(1, len(parameter.Names))
		}
		position := files.PositionFor(declared.Pos(), false)
		functions = append(functions, function{
			Name: declared.Name.Name, Line: position.Line,
			Column: position.Column, Parameters: count,
		})
	}

	if err := json.NewEncoder(os.Stdout).Encode(functions); err != nil {
		fmt.Fprintln(os.Stderr, "Could not write the probe report.")
		os.Exit(2)
	}
}
