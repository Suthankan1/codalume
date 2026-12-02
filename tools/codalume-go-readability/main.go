// Report Go declaration parameter counts from a source snapshot on stdin.
package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"go/ast"
	"go/parser"
	"go/scanner"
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

type parseFinding struct {
	Line    int    `json:"line"`
	Column  int    `json:"column"`
	Message string `json:"message"`
}

type report struct {
	SchemaVersion int           `json:"schema_version"`
	Functions     []function    `json:"functions"`
	ParseError    *parseFinding `json:"parse_error"`
}

func parseFailure(files *token.FileSet, err error) (*parseFinding, error) {
	parsed, ok := err.(scanner.ErrorList)
	if !ok || len(parsed) == 0 {
		return nil, errors.New("Go parser returned an unsupported failure")
	}
	var source *token.File
	files.Iterate(func(file *token.File) bool {
		source = file
		return false
	})
	offset := parsed[0].Pos.Offset
	if source == nil || offset < 0 || offset > source.Size() {
		return nil, errors.New("Go parser returned an invalid error position")
	}
	position := source.PositionFor(source.Pos(offset), false)
	return &parseFinding{position.Line, position.Column, parsed[0].Msg}, nil
}

func inspect(source []byte) (report, error) {
	result := report{SchemaVersion: 1, Functions: make([]function, 0)}
	files := token.NewFileSet()
	syntax, err := parser.ParseFile(files, "stdin.go", source, parser.SkipObjectResolution)
	if err != nil {
		result.ParseError, err = parseFailure(files, err)
		return result, err
	}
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
		result.Functions = append(result.Functions, function{
			Name:       declared.Name.Name,
			Line:       position.Line,
			Column:     position.Column,
			Parameters: count,
		})
	}
	return result, nil
}

func main() {
	source, err := io.ReadAll(io.LimitReader(os.Stdin, maxSourceBytes+1))
	if err != nil || len(source) > maxSourceBytes {
		fmt.Fprintln(os.Stderr, "Could not read a Go snapshot within 8 MiB.")
		os.Exit(2)
	}
	result, err := inspect(source)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	if err := json.NewEncoder(os.Stdout).Encode(result); err != nil {
		fmt.Fprintln(os.Stderr, "Could not write the Go readability report.")
		os.Exit(2)
	}
}
