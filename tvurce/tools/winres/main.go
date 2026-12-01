// winres vytvoří soubor s windowsovými prostředky (.syso), který linker Go vloží do .exe:
// ikonu aplikace, manifest (správné DPI, spuštění bez práv správce) a informace o verzi
// (karta „Podrobnosti“ ve vlastnostech souboru).
//
//	go run ./tools/winres -ico win/ikona.ico -version 0.2.0 -out rsrc_windows_amd64.syso
//
// Používá jen standardní knihovnu. Formát odpovídá tomu, co od objektu .syso čeká linker Go
// (cmd/link: .rsrc$01 = strom prostředků s relokacemi, .rsrc$02 = data). Spouští se ručně přes
// tools/winres.sh, když se změní ikona nebo verze; výsledný .syso je v repozitáři.
package main

import (
	"bytes"
	"encoding/binary"
	"flag"
	"fmt"
	"os"
	"sort"
	"strconv"
	"strings"
	"unicode/utf16"
)

// Typy prostředků.
const (
	rtIcon      = 3
	rtGroupIcon = 14
	rtVersion   = 16
	rtManifest  = 24
)

// resource je jedno prostředek: typ / název (číslo nebo text) / jazyk → data.
type resource struct {
	typ  uint16
	id   uint16 // platí, když name == ""
	name string // textový název (např. "APP"); má přednost před id
	lang uint16
	data []byte
}

func main() {
	icoPath := flag.String("ico", "", "soubor .ico s ikonou aplikace")
	version := flag.String("version", "", "verze aplikace, např. 0.2.0")
	out := flag.String("out", "rsrc_windows_amd64.syso", "výstupní soubor")
	flag.Parse()
	if *icoPath == "" || *version == "" {
		fmt.Fprintln(os.Stderr, "chybí -ico nebo -version")
		os.Exit(2)
	}
	ico, err := os.ReadFile(*icoPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	res, err := buildResources(ico, *version)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	obj := buildCOFF(res)
	if err := os.WriteFile(*out, obj, 0o644); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	fmt.Printf("zapsáno %s (%d prostředků, %d B)\n", *out, len(res), len(obj))
}

// buildResources složí všechna prostředky aplikace.
func buildResources(ico []byte, version string) ([]resource, error) {
	images, err := parseICO(ico)
	if err != nil {
		return nil, err
	}
	var res []resource

	// Ikony: každá velikost je prostředek RT_ICON, skupina RT_GROUP_ICON „APP“ je spojuje.
	group := new(bytes.Buffer)
	binary.Write(group, binary.LittleEndian, [3]uint16{0, 1, uint16(len(images))})
	for i, im := range images {
		id := uint16(i + 1)
		res = append(res, resource{typ: rtIcon, id: id, lang: 0, data: im.data})
		group.Write([]byte{im.width, im.height, im.colors, 0})
		binary.Write(group, binary.LittleEndian, im.planes)
		binary.Write(group, binary.LittleEndian, im.bits)
		binary.Write(group, binary.LittleEndian, uint32(len(im.data)))
		binary.Write(group, binary.LittleEndian, id)
	}
	res = append(res, resource{typ: rtGroupIcon, name: "APP", lang: 0, data: group.Bytes()})

	vi, err := versionInfo(version)
	if err != nil {
		return nil, err
	}
	res = append(res, resource{typ: rtVersion, id: 1, lang: 0x0405, data: vi})
	res = append(res, resource{typ: rtManifest, id: 1, lang: 0x0409, data: []byte(manifest(version))})
	return res, nil
}

type icoImage struct {
	width, height, colors byte
	planes, bits          uint16
	data                  []byte
}

func parseICO(b []byte) ([]icoImage, error) {
	if len(b) < 6 || binary.LittleEndian.Uint16(b[0:]) != 0 || binary.LittleEndian.Uint16(b[2:]) != 1 {
		return nil, fmt.Errorf("není platný soubor .ico")
	}
	n := int(binary.LittleEndian.Uint16(b[4:]))
	if n == 0 || len(b) < 6+16*n {
		return nil, fmt.Errorf("ikona neobsahuje žádný obrázek")
	}
	var images []icoImage
	for i := 0; i < n; i++ {
		e := b[6+16*i:]
		size := int(binary.LittleEndian.Uint32(e[8:]))
		off := int(binary.LittleEndian.Uint32(e[12:]))
		if off < 0 || size <= 0 || off+size > len(b) {
			return nil, fmt.Errorf("obrázek %d v ikoně je poškozený", i)
		}
		images = append(images, icoImage{
			width: e[0], height: e[1], colors: e[2],
			planes: binary.LittleEndian.Uint16(e[4:]), bits: binary.LittleEndian.Uint16(e[6:]),
			data: b[off : off+size],
		})
	}
	return images, nil
}

// manifest je XML manifest aplikace.
func manifest(version string) string {
	v := versionQuad(version)
	return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <assemblyIdentity type="win32" name="cz.bein.golem.tvurce" version="` + v + `" processorArchitecture="*"/>
  <description>Golem Tvůrce</description>
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3">
    <security>
      <requestedPrivileges>
        <requestedExecutionLevel level="asInvoker" uiAccess="false"/>
      </requestedPrivileges>
    </security>
  </trustInfo>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1">
    <application>
      <supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/>
    </application>
  </compatibility>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>
      <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2,PerMonitor</dpiAwareness>
      <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
    </windowsSettings>
  </application>
  <dependency>
    <dependentAssembly>
      <assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0" processorArchitecture="*" publicKeyToken="6595b64144ccf1df" language="*"/>
    </dependentAssembly>
  </dependency>
</assembly>
`
}

// versionQuad převede „0.2.0“ na „0.2.0.0“.
func versionQuad(v string) string {
	parts := strings.Split(v, ".")
	for len(parts) < 4 {
		parts = append(parts, "0")
	}
	return strings.Join(parts[:4], ".")
}

func versionNumbers(v string) [4]uint16 {
	var n [4]uint16
	for i, p := range strings.Split(versionQuad(v), ".") {
		x, _ := strconv.Atoi(p)
		n[i] = uint16(x)
	}
	return n
}

// ---- VS_VERSIONINFO ----

func utf16z(s string) []byte {
	u := utf16.Encode([]rune(s))
	u = append(u, 0)
	b := make([]byte, 2*len(u))
	for i, c := range u {
		binary.LittleEndian.PutUint16(b[2*i:], c)
	}
	return b
}

func pad4(b *bytes.Buffer) {
	for b.Len()%4 != 0 {
		b.WriteByte(0)
	}
}

// verNode je jeden uzel struktury verze: hlavička, klíč, hodnota a podřízené uzly.
// wLength nezahrnuje doplnění za uzlem; mezi sourozenci se doplňuje na násobek 4 bajtů.
func verNode(key string, wType uint16, valueWords uint16, value []byte, children ...[]byte) []byte {
	var b bytes.Buffer
	b.Write(make([]byte, 6)) // wLength, wValueLength, wType doplníme na konci
	b.Write(utf16z(key))
	pad4(&b)
	b.Write(value)
	for _, c := range children {
		pad4(&b)
		b.Write(c)
	}
	out := b.Bytes()
	binary.LittleEndian.PutUint16(out[0:], uint16(len(out)))
	binary.LittleEndian.PutUint16(out[2:], valueWords)
	binary.LittleEndian.PutUint16(out[4:], wType)
	return out
}

func versionInfo(version string) ([]byte, error) {
	n := versionNumbers(version)
	ms := uint32(n[0])<<16 | uint32(n[1])
	ls := uint32(n[2])<<16 | uint32(n[3])
	var fixed bytes.Buffer
	for _, v := range []uint32{
		0xFEEF04BD, 0x00010000, // podpis, verze struktury
		ms, ls, ms, ls, // verze souboru a produktu
		0x3F, 0, // masky a příznaky
		0x00040004, // VOS_NT_WINDOWS32
		1, 0, 0, 0, // VFT_APP, podtyp, datum
	} {
		binary.Write(&fixed, binary.LittleEndian, v)
	}
	if fixed.Len() != 52 {
		return nil, fmt.Errorf("VS_FIXEDFILEINFO má mít 52 bajtů, má %d", fixed.Len())
	}

	info := [][2]string{
		{"CompanyName", "bein.cz"},
		{"FileDescription", "Golem Tvůrce – vytvoří přenosný Golem OS na externí SSD"},
		{"FileVersion", version},
		{"InternalName", "golem-tvurce"},
		{"LegalCopyright", "Golem OS, golem.bein.cz"},
		{"OriginalFilename", "GolemTvurce-Windows.exe"},
		{"ProductName", "Golem Tvůrce"},
		{"ProductVersion", version},
	}
	sort.SliceStable(info, func(i, j int) bool { return info[i][0] < info[j][0] })
	var strs [][]byte
	for _, kv := range info {
		val := utf16z(kv[1])
		strs = append(strs, verNode(kv[0], 1, uint16(len(val)/2), val))
	}
	table := verNode("040504B0", 1, 0, nil, strs...) // čeština, Unicode
	stringFileInfo := verNode("StringFileInfo", 1, 0, nil, table)

	translation := make([]byte, 4)
	binary.LittleEndian.PutUint32(translation, 0x04B00405)
	varNode := verNode("Translation", 0, 4, translation)
	varFileInfo := verNode("VarFileInfo", 1, 0, nil, varNode)

	return verNode("VS_VERSION_INFO", 0, 52, fixed.Bytes(), stringFileInfo, varFileInfo), nil
}

// ---- strom prostředků + objekt COFF ----

type langEntry struct {
	lang uint16
	res  *resource
}

type nameEntry struct {
	id    uint16
	name  string
	langs []langEntry
}

type typeEntry struct {
	typ   uint16
	names []nameEntry
}

func buildCOFF(res []resource) []byte {
	// Seskupení: typ → název → jazyk.
	byType := map[uint16]map[string]*nameEntry{}
	for i := range res {
		r := &res[i]
		key := fmt.Sprintf("%d", r.id)
		if r.name != "" {
			key = "n:" + strings.ToUpper(r.name)
		}
		if byType[r.typ] == nil {
			byType[r.typ] = map[string]*nameEntry{}
		}
		ne := byType[r.typ][key]
		if ne == nil {
			ne = &nameEntry{id: r.id, name: r.name}
			byType[r.typ][key] = ne
		}
		ne.langs = append(ne.langs, langEntry{r.lang, r})
	}
	var types []typeEntry
	for t, names := range byType {
		te := typeEntry{typ: t}
		for _, ne := range names {
			sort.Slice(ne.langs, func(i, j int) bool { return ne.langs[i].lang < ne.langs[j].lang })
			te.names = append(te.names, *ne)
		}
		// Pojmenované záznamy první (podle jména), pak číselné podle čísla.
		sort.Slice(te.names, func(i, j int) bool {
			a, b := te.names[i], te.names[j]
			if (a.name != "") != (b.name != "") {
				return a.name != ""
			}
			if a.name != "" {
				return strings.ToUpper(a.name) < strings.ToUpper(b.name)
			}
			return a.id < b.id
		})
		types = append(types, te)
	}
	sort.Slice(types, func(i, j int) bool { return types[i].typ < types[j].typ })

	// Rozvržení stromu: kořen, adresáře typů, adresáře názvů, datové záznamy, řetězce názvů.
	dirSize := func(n int) int { return 16 + 8*n }
	off := dirSize(len(types))
	typeDirOff := make([]int, len(types))
	for i, t := range types {
		typeDirOff[i] = off
		off += dirSize(len(t.names))
	}
	nameDirOff := make([][]int, len(types))
	for i, t := range types {
		nameDirOff[i] = make([]int, len(t.names))
		for j, n := range t.names {
			nameDirOff[i][j] = off
			off += dirSize(len(n.langs))
		}
	}
	dataEntryOff := map[*resource]int{}
	for _, t := range types {
		for _, n := range t.names {
			for _, l := range n.langs {
				dataEntryOff[l.res] = off
				off += 16
			}
		}
	}
	nameStrOff := map[string]int{}
	var nameStrs bytes.Buffer
	for _, t := range types {
		for _, n := range t.names {
			if n.name == "" {
				continue
			}
			if _, ok := nameStrOff[n.name]; ok {
				continue
			}
			nameStrOff[n.name] = off + nameStrs.Len()
			u := utf16.Encode([]rune(strings.ToUpper(n.name)))
			binary.Write(&nameStrs, binary.LittleEndian, uint16(len(u)))
			for _, c := range u {
				binary.Write(&nameStrs, binary.LittleEndian, c)
			}
		}
	}
	treeSize := off + nameStrs.Len()
	treeSize = (treeSize + 3) &^ 3

	// Data (.rsrc$02): každý blok zarovnaný na 4 bajty; symbol $R… ukazuje na jeho začátek.
	var data bytes.Buffer
	blobOff := map[*resource]int{}
	var order []*resource
	for _, t := range types {
		for _, n := range t.names {
			for _, l := range n.langs {
				pad4(&data)
				blobOff[l.res] = data.Len()
				order = append(order, l.res)
				data.Write(l.res.data)
			}
		}
	}
	pad4(&data)

	// Strom.
	tree := make([]byte, treeSize)
	put16 := func(o int, v uint16) { binary.LittleEndian.PutUint16(tree[o:], v) }
	put32 := func(o int, v uint32) { binary.LittleEndian.PutUint32(tree[o:], v) }
	writeDir := func(o, named, ids int) {
		put16(o+12, uint16(named))
		put16(o+14, uint16(ids))
	}
	writeDir(0, 0, len(types))
	for i, t := range types {
		put32(16+8*i, uint32(t.typ))
		put32(16+8*i+4, 0x80000000|uint32(typeDirOff[i]))
		named := 0
		for _, n := range t.names {
			if n.name != "" {
				named++
			}
		}
		writeDir(typeDirOff[i], named, len(t.names)-named)
		for j, n := range t.names {
			e := typeDirOff[i] + 16 + 8*j
			if n.name != "" {
				put32(e, 0x80000000|uint32(nameStrOff[n.name]))
			} else {
				put32(e, uint32(n.id))
			}
			put32(e+4, 0x80000000|uint32(nameDirOff[i][j]))
			writeDir(nameDirOff[i][j], 0, len(n.langs))
			for k, l := range n.langs {
				le := nameDirOff[i][j] + 16 + 8*k
				put32(le, uint32(l.lang))
				put32(le+4, uint32(dataEntryOff[l.res]))
				d := dataEntryOff[l.res]
				put32(d, 0) // RVA doplní linker přes relokaci (přičte symbol $R…)
				put32(d+4, uint32(len(l.res.data)))
				put32(d+8, 0)  // kódová stránka
				put32(d+12, 0) // rezerva
			}
		}
	}
	copy(tree[off:], nameStrs.Bytes())

	// COFF objekt: hlavička, 2 sekce, tabulka relokací, data, symboly.
	const (
		fileHeader    = 20
		sectionHeader = 40
		relocSize     = 10
		symbolSize    = 18
	)
	nsym := 2 + len(order)
	treeRaw := fileHeader + 2*sectionHeader
	relocRaw := treeRaw + len(tree)
	dataRaw := relocRaw + relocSize*len(order)
	symRaw := dataRaw + data.Len()

	var out bytes.Buffer
	w := func(v any) { binary.Write(&out, binary.LittleEndian, v) }
	// Hlavička souboru.
	w(uint16(0x8664)) // IMAGE_FILE_MACHINE_AMD64
	w(uint16(2))      // počet sekcí
	w(uint32(0))      // čas
	w(uint32(symRaw))
	w(uint32(nsym))
	w(uint16(0)) // volitelná hlavička
	w(uint16(0)) // příznaky
	section := func(name string, size, raw, relocs, nrel int) {
		var n [8]byte
		copy(n[:], name)
		out.Write(n[:])
		w(uint32(0)) // VirtualSize
		w(uint32(0)) // VirtualAddress
		w(uint32(size))
		w(uint32(raw))
		w(uint32(relocs))
		w(uint32(0)) // čísla řádků
		w(uint16(nrel))
		w(uint16(0))
		w(uint32(0x40000040)) // IMAGE_SCN_CNT_INITIALIZED_DATA | IMAGE_SCN_MEM_READ
	}
	section(".rsrc$01", len(tree), treeRaw, relocRaw, len(order))
	section(".rsrc$02", data.Len(), dataRaw, 0, 0)
	out.Write(tree)
	// Relokace: pole OffsetToData každého datového záznamu ukazuje na symbol $R… svého bloku.
	for i, r := range order {
		w(uint32(dataEntryOff[r]))
		w(uint32(2 + i)) // index symbolu (první dva jsou sekce)
		w(uint16(3))     // IMAGE_REL_AMD64_ADDR32NB
	}
	out.Write(data.Bytes())
	// Symboly.
	symbol := func(name string, value uint32, sect int16) {
		var n [8]byte
		copy(n[:], name)
		out.Write(n[:])
		w(value)
		w(sect)
		w(uint16(0))     // typ
		out.WriteByte(3) // IMAGE_SYM_CLASS_STATIC
		out.WriteByte(0) // bez pomocných záznamů
	}
	symbol(".rsrc$01", 0, 1)
	symbol(".rsrc$02", 0, 2)
	for _, r := range order {
		symbol(fmt.Sprintf("$R%06x", blobOff[r]), uint32(blobOff[r]), 2)
	}
	w(uint32(4)) // tabulka řetězců: jen její velikost (názvy se vejdou do 8 bajtů)
	return out.Bytes()
}
