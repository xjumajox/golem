package main

import (
	"os/exec"
	"strings"
	"testing"
)

func TestSha512CryptKnownVectors(t *testing.T) {
	// Testovací vektory ze specifikace (výchozí počet kol 5000).
	cases := []struct{ pw, salt, want string }{
		{"Hello world!", "saltstring",
			"$6$saltstring$svn8UoSVapNtMuq1ukKS4tPQd8iKwSMHWjl/O817G3uBnIFNjnQJuesI68u4OTLiBFdcbYEdFCoEOfaS35inz1"},
	}
	for _, c := range cases {
		if got := sha512Crypt(c.pw, c.salt); got != c.want {
			t.Errorf("sha512Crypt(%q,%q) = %s, chci %s", c.pw, c.salt, got, c.want)
		}
	}
}

func TestSha512CryptAgainstOpenSSL(t *testing.T) {
	if _, err := exec.LookPath("openssl"); err != nil {
		t.Skip("openssl není k dispozici")
	}
	for _, pw := range []string{"golem", "Příliš žluťoučký kůň", strings.Repeat("dlouhé heslo ", 12), "a"} {
		salt := randomSalt(16)
		// Heslo jde přes standardní vstup, ne přes argument: Windows předává argumenty přes
		// kódovou stránku a OpenSSL by dostal rozbitou diakritiku (hash by se lišil jen v testu).
		cmd := exec.Command("openssl", "passwd", "-6", "-salt", salt, "-stdin")
		cmd.Stdin = strings.NewReader(pw + "\n")
		out, err := cmd.Output()
		if err != nil {
			t.Fatal(err)
		}
		if got, want := sha512Crypt(pw, salt), strings.TrimSpace(string(out)); got != want {
			t.Errorf("heslo %q: %s != %s", pw, got, want)
		}
	}
}
