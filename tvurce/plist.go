package main

import (
	"encoding/xml"
	"fmt"
	"io"
	"strconv"
	"strings"
)

// Minimální čtečka XML plistů (výstup `diskutil … -plist`), bez závislostí.
func parsePlist(r io.Reader) (any, error) {
	dec := xml.NewDecoder(r)
	for {
		tok, err := dec.Token()
		if err != nil {
			return nil, err
		}
		if se, ok := tok.(xml.StartElement); ok && se.Name.Local != "plist" {
			return parsePlistValue(dec, se)
		}
	}
}

func parsePlistValue(dec *xml.Decoder, se xml.StartElement) (any, error) {
	switch se.Name.Local {
	case "dict":
		m := map[string]any{}
		var key string
		for {
			tok, err := dec.Token()
			if err != nil {
				return nil, err
			}
			switch t := tok.(type) {
			case xml.StartElement:
				if t.Name.Local == "key" {
					var k string
					if err := dec.DecodeElement(&k, &t); err != nil {
						return nil, err
					}
					key = k
				} else {
					v, err := parsePlistValue(dec, t)
					if err != nil {
						return nil, err
					}
					m[key] = v
				}
			case xml.EndElement:
				return m, nil
			}
		}
	case "array":
		var a []any
		for {
			tok, err := dec.Token()
			if err != nil {
				return nil, err
			}
			switch t := tok.(type) {
			case xml.StartElement:
				v, err := parsePlistValue(dec, t)
				if err != nil {
					return nil, err
				}
				a = append(a, v)
			case xml.EndElement:
				return a, nil
			}
		}
	case "true", "false":
		if err := dec.Skip(); err != nil {
			return nil, err
		}
		return se.Name.Local == "true", nil
	default:
		var s string
		if err := dec.DecodeElement(&s, &se); err != nil {
			return nil, err
		}
		s = strings.TrimSpace(s)
		switch se.Name.Local {
		case "integer":
			return strconv.ParseInt(s, 10, 64)
		case "real":
			return strconv.ParseFloat(s, 64)
		case "string", "date", "data":
			return s, nil
		}
		return nil, fmt.Errorf("neznámý prvek plistu %s", se.Name.Local)
	}
}

func plistString(m map[string]any, k string) string {
	s, _ := m[k].(string)
	return s
}

func plistInt(m map[string]any, keys ...string) int64 {
	for _, k := range keys {
		if v, ok := m[k].(int64); ok && v > 0 {
			return v
		}
	}
	return 0
}

func plistBool(m map[string]any, k string) bool {
	b, _ := m[k].(bool)
	return b
}
