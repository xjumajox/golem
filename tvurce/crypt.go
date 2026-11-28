package main

import (
	"crypto/rand"
	"crypto/sha512"
	"strings"
)

// SHA-512 crypt ($6$) podle specifikace Ulricha Dreppera – formát hesel v /etc/shadow.
// Heslo tak nikdy neopustí počítač, na disk se zapíše jen jeho otisk.

const itoa64 = "./0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"

func randomSalt(n int) string {
	b := make([]byte, n)
	if _, err := rand.Read(b); err != nil {
		panic(err)
	}
	var s strings.Builder
	for _, x := range b {
		s.WriteByte(itoa64[int(x)%64])
	}
	return s.String()
}

func sha512Crypt(password, salt string) string {
	const rounds = 5000
	if len(salt) > 16 {
		salt = salt[:16]
	}
	pw, sl := []byte(password), []byte(salt)

	hb := sha512.New()
	hb.Write(pw)
	hb.Write(sl)
	hb.Write(pw)
	b := hb.Sum(nil)

	ha := sha512.New()
	ha.Write(pw)
	ha.Write(sl)
	cnt := len(pw)
	for ; cnt > 64; cnt -= 64 {
		ha.Write(b)
	}
	ha.Write(b[:cnt])
	for cnt = len(pw); cnt > 0; cnt >>= 1 {
		if cnt&1 != 0 {
			ha.Write(b)
		} else {
			ha.Write(pw)
		}
	}
	a := ha.Sum(nil)

	hdp := sha512.New()
	for i := 0; i < len(pw); i++ {
		hdp.Write(pw)
	}
	dp := hdp.Sum(nil)
	p := make([]byte, 0, len(pw))
	for cnt = len(pw); cnt >= 64; cnt -= 64 {
		p = append(p, dp...)
	}
	p = append(p, dp[:cnt]...)

	hds := sha512.New()
	for i := 0; i < 16+int(a[0]); i++ {
		hds.Write(sl)
	}
	ds := hds.Sum(nil)
	s := make([]byte, 0, len(sl))
	for cnt = len(sl); cnt >= 64; cnt -= 64 {
		s = append(s, ds...)
	}
	s = append(s, ds[:cnt]...)

	c := a
	for i := 0; i < rounds; i++ {
		h := sha512.New()
		if i&1 != 0 {
			h.Write(p)
		} else {
			h.Write(c)
		}
		if i%3 != 0 {
			h.Write(s)
		}
		if i%7 != 0 {
			h.Write(p)
		}
		if i&1 != 0 {
			h.Write(c)
		} else {
			h.Write(p)
		}
		c = h.Sum(nil)
	}

	var out strings.Builder
	out.WriteString("$6$" + salt + "$")
	enc := func(b2, b1, b0 byte, n int) {
		w := uint(b2)<<16 | uint(b1)<<8 | uint(b0)
		for ; n > 0; n-- {
			out.WriteByte(itoa64[w&0x3f])
			w >>= 6
		}
	}
	order := [][3]int{
		{0, 21, 42}, {22, 43, 1}, {44, 2, 23}, {3, 24, 45}, {25, 46, 4}, {47, 5, 26}, {6, 27, 48},
		{28, 49, 7}, {50, 8, 29}, {9, 30, 51}, {31, 52, 10}, {53, 11, 32}, {12, 33, 54}, {34, 55, 13},
		{56, 14, 35}, {15, 36, 57}, {37, 58, 16}, {59, 17, 38}, {18, 39, 60}, {40, 61, 19}, {62, 20, 41},
	}
	for _, t := range order {
		enc(c[t[0]], c[t[1]], c[t[2]], 4)
	}
	enc(0, 0, c[63], 2)
	return out.String()
}
