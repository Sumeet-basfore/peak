// Peak's Go Toolchain Adapter: the real Go parser (go/parser) and type checker (go/types).
//
// Reads {"source": "..."} on stdin, writes the Stage data as JSON on stdout. It parses and type-checks
// only; it never runs the user's program (ADR-0002). A snippet without a package clause is checked as
// `package main`, and line numbers are shifted back so they match what the learner typed.
package main

import (
	"encoding/json"
	"fmt"
	"go/ast"
	"go/importer"
	"go/parser"
	"go/scanner"
	"go/token"
	"go/types"
	"io"
	"os"
	"reflect"
	"strings"
)

type position struct {
	Line   int `json:"line"`
	Column int `json:"column"`
}

type tokenOut struct {
	Type    string `json:"type"`
	Kind    string `json:"kind"`
	Text    string `json:"text"`
	Line    int    `json:"line"`
	Column  int    `json:"column"`
	EndLine int    `json:"endLine"`
	EndCol  int    `json:"endColumn"`
}

type treeOut struct {
	Kind     string    `json:"kind"`
	Field    *string   `json:"field"`
	Label    *string   `json:"label"`
	Line     int       `json:"line"`
	Column   int       `json:"column"`
	EndLine  int       `json:"endLine"`
	EndCol   int       `json:"endColumn"`
	Children []treeOut `json:"children"`
}

type diagOut struct {
	Message string `json:"message"`
	Line    *int   `json:"line"`
	Column  *int   `json:"column"`
	Stage   string `json:"stage"`
}

type declOut struct {
	Name   string `json:"name"`
	Kind   string `json:"kind"`
	Type   string `json:"type"`
	Line   int    `json:"line"`
	Column int    `json:"column"`
}

type output struct {
	Tokens          []tokenOut `json:"tokens"`
	SyntaxTree      *treeOut   `json:"syntaxTree"`
	SyntaxDiags     []diagOut  `json:"syntaxDiagnostics"`
	SemanticDiags   []diagOut  `json:"semanticDiagnostics"`
	SemanticInfo    []declOut  `json:"semanticInfo"`
	ParseFailed     bool       `json:"parseFailed"`
	LineShift       int        `json:"lineShift"`
}

var hasPackageClause = func(src string) bool {
	for _, line := range strings.Split(src, "\n") {
		t := strings.TrimSpace(line)
		if t == "" || strings.HasPrefix(t, "//") {
			continue
		}
		return strings.HasPrefix(t, "package ")
	}
	return false
}

func tokenType(tok token.Token) string {
	switch {
	case tok == token.IDENT:
		return "NAME"
	case tok.IsLiteral():
		if tok == token.STRING || tok == token.CHAR {
			return "STRING"
		}
		return "NUMBER"
	case tok.IsKeyword():
		return "KEYWORD"
	case tok.IsOperator():
		return "OP"
	}
	return "OTHER"
}

func tokens(src string, shift int) []tokenOut {
	fset := token.NewFileSet()
	file := fset.AddFile("snippet.go", fset.Base(), len(src))
	var s scanner.Scanner
	s.Init(file, []byte(src), nil, 0)
	var out []tokenOut
	for {
		pos, tok, lit := s.Scan()
		if tok == token.EOF {
			break
		}
		if tok == token.SEMICOLON && lit == "\n" {
			continue // automatic semicolon, not written by the learner
		}
		text := lit
		if text == "" {
			text = tok.String()
		}
		start := fset.Position(pos)
		end := fset.Position(token.Pos(int(pos) + len(text)))
		out = append(out, tokenOut{
			Type: tokenType(tok), Kind: tok.String(), Text: text,
			Line: start.Line - shift, Column: start.Column,
			EndLine: end.Line - shift, EndCol: end.Column,
		})
	}
	return out
}

func childrenOf(n ast.Node) []ast.Node {
	var out []ast.Node
	ast.Inspect(n, func(c ast.Node) bool {
		if c == nil || c == n {
			return true
		}
		out = append(out, c)
		return false
	})
	return out
}

func labelOf(n ast.Node) *string {
	var s string
	switch v := n.(type) {
	case *ast.Ident:
		s = v.Name
	case *ast.BasicLit:
		s = v.Value
	case *ast.FuncDecl:
		s = v.Name.Name
	case *ast.GenDecl:
		return nil
	case *ast.TypeSpec:
		s = v.Name.Name
	case *ast.ValueSpec:
		if len(v.Names) > 0 {
			s = v.Names[0].Name
		}
	case *ast.Field:
		if len(v.Names) > 0 {
			s = v.Names[0].Name
		}
	default:
		return nil
	}
	if s == "" {
		return nil
	}
	return &s
}

func tree(fset *token.FileSet, n ast.Node, shift int) treeOut {
	start := fset.Position(n.Pos())
	end := fset.Position(n.End())
	kind := strings.TrimPrefix(reflect.TypeOf(n).String(), "*ast.")
	out := treeOut{
		Kind: kind, Label: labelOf(n),
		Line: start.Line - shift, Column: start.Column,
		EndLine: end.Line - shift, EndCol: end.Column,
		Children: []treeOut{},
	}
	for _, c := range childrenOf(n) {
		out.Children = append(out.Children, tree(fset, c, shift))
	}
	return out
}

func diagFromPos(fset *token.FileSet, pos token.Pos, msg, stage string, shift int) diagOut {
	p := fset.Position(pos)
	line := p.Line - shift
	col := p.Column
	if line < 1 {
		line = 1
	}
	return diagOut{Message: msg, Line: &line, Column: &col, Stage: stage}
}

func run(src string) output {
	shift := 0
	code := src
	if !hasPackageClause(src) {
		code = "package main\n" + src
		shift = 1
	}
	fset := token.NewFileSet()
	out := output{LineShift: shift, SyntaxDiags: []diagOut{}, SemanticDiags: []diagOut{}, SemanticInfo: []declOut{}}
	out.Tokens = tokens(src, shift)

	file, err := parser.ParseFile(fset, "snippet.go", code, parser.AllErrors)
	if err != nil {
		out.ParseFailed = true
		if list, ok := err.(scanner.ErrorList); ok {
			for _, e := range list {
				line := e.Pos.Line - shift
				if line < 1 {
					line = 1
				}
				col := e.Pos.Column
				msg := e.Msg
				out.SyntaxDiags = append(out.SyntaxDiags, diagOut{Message: msg, Line: &line, Column: &col, Stage: "syntax"})
			}
		} else {
			msg := err.Error()
			out.SyntaxDiags = append(out.SyntaxDiags, diagOut{Message: msg, Stage: "syntax"})
		}
	}
	if file != nil {
		t := tree(fset, file, shift)
		out.SyntaxTree = &t
	}
	if file == nil || out.ParseFailed {
		return out
	}

	info := &types.Info{Defs: map[*ast.Ident]types.Object{}}
	conf := types.Config{
		Importer: importer.ForCompiler(fset, "source", nil),
		Error: func(err error) {
			if te, ok := err.(types.Error); ok {
				out.SemanticDiags = append(out.SemanticDiags, diagFromPos(fset, te.Pos, te.Msg, "semantic", shift))
			}
		},
	}
	_, _ = conf.Check("main", fset, []*ast.File{file}, info)

	for id, obj := range info.Defs {
		if obj == nil || id.Name == "_" {
			continue
		}
		p := fset.Position(id.Pos())
		kind := "variable"
		switch obj.(type) {
		case *types.Func:
			kind = "function"
		case *types.TypeName:
			kind = "type"
		case *types.Const:
			kind = "constant"
		case *types.PkgName:
			kind = "package"
		}
		out.SemanticInfo = append(out.SemanticInfo, declOut{
			Name: id.Name, Kind: kind, Type: types.TypeString(obj.Type(), nil),
			Line: p.Line - shift, Column: p.Column,
		})
	}
	return out
}

func main() {
	raw, err := io.ReadAll(os.Stdin)
	if err != nil {
		fmt.Fprintln(os.Stdout, `{"error":"could not read input"}`)
		os.Exit(1)
	}
	var in struct {
		Source string `json:"source"`
	}
	if err := json.Unmarshal(raw, &in); err != nil {
		fmt.Fprintln(os.Stdout, `{"error":"input is not valid JSON"}`)
		os.Exit(1)
	}
	res := run(in.Source)
	enc := json.NewEncoder(os.Stdout)
	if err := enc.Encode(res); err != nil {
		fmt.Fprintln(os.Stdout, `{"error":"could not encode result"}`)
		os.Exit(1)
	}
}
