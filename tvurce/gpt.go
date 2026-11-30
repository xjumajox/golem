package main

import (
	"encoding/binary"
	"errors"
	"hash/crc32"
)

const gptSector = 512

// fixGPT přizpůsobí tabulku oddílů na začátku obrazu skutečné velikosti disku. Obraz je malý
// (asi 16 GB), takže jeho záložní hlavička GPT by po zápisu na větší disk ležela uprostřed disku
// a ne na jeho konci. macOS i Linux to snesou, ale pevný software počítače (UEFI, Apple EFI)
// má právo takovou tabulku odmítnout. Tohle dělají i správné nástroje (`sgdisk -e`).
//
// first jsou první bajty obrazu (ochranný MBR, hlavička GPT, pole oddílů) a mění se na místě.
// Vrací záložní tabulku (pole oddílů + hlavička) a její pozici na disku; nil, když není co měnit
// (tabulka není GPT, má špatný kontrolní součet, nebo už je na konci disku). Chybu vrací jen
// tehdy, když tabulka nejde bezpečně přizpůsobit (oddíl by přesahoval nový konec).
func fixGPT(first []byte, diskSize int64) (backup []byte, backupOff int64, err error) {
	le := binary.LittleEndian
	if len(first) < 34*gptSector || string(first[gptSector:gptSector+8]) != "EFI PART" || diskSize%gptSector != 0 {
		return nil, 0, nil
	}
	h := first[gptSector : 2*gptSector]
	hsz := int(le.Uint32(h[12:16]))
	if hsz < 92 || hsz > gptSector {
		return nil, 0, nil
	}
	crcAt := func(hdr []byte) uint32 {
		c := make([]byte, hsz)
		copy(c, hdr[:hsz])
		le.PutUint32(c[16:20], 0)
		return crc32.ChecksumIEEE(c)
	}
	if crcAt(h) != le.Uint32(h[16:20]) || le.Uint64(h[24:32]) != 1 {
		return nil, 0, nil
	}
	entLBA, n, esz := le.Uint64(h[72:80]), int(le.Uint32(h[80:84])), int(le.Uint32(h[84:88]))
	entBytes := n * esz
	if esz < 128 || entBytes <= 0 || (int(entLBA)*gptSector)+entBytes > len(first) {
		return nil, 0, nil
	}
	ents := first[int(entLBA)*gptSector : int(entLBA)*gptSector+entBytes]
	if crc32.ChecksumIEEE(ents) != le.Uint32(h[88:92]) {
		return nil, 0, nil
	}
	entSectors := int64((entBytes + gptSector - 1) / gptSector)
	lastLBA := diskSize/gptSector - 1
	alt := int64(le.Uint64(h[32:40]))
	if alt == lastLBA {
		return nil, 0, nil
	}
	if lastLBA < alt {
		return nil, 0, errors.New("disk je menší než tabulka oddílů v obrazu")
	}
	newLast := lastLBA - entSectors - 1
	// Žádný oddíl nesmí přesahovat nový konec použitelné oblasti.
	for i := 0; i < n; i++ {
		e := ents[i*esz : (i+1)*esz]
		empty := true
		for _, b := range e[:16] {
			if b != 0 {
				empty = false
				break
			}
		}
		if !empty && int64(le.Uint64(e[40:48])) > newLast {
			return nil, 0, errors.New("oddíl v obrazu přesahuje konec disku")
		}
	}

	// Záložní hlavička = kopie hlavní s prohozenými adresami.
	bh := make([]byte, gptSector)
	copy(bh, h[:hsz])
	le.PutUint64(bh[24:32], uint64(lastLBA))
	le.PutUint64(bh[32:40], 1)
	le.PutUint64(bh[48:56], uint64(newLast))
	le.PutUint64(bh[72:80], uint64(lastLBA-entSectors))
	le.PutUint32(bh[16:20], crcAt(bh))

	// Hlavní hlavička: jen adresa zálohy a konec použitelné oblasti.
	le.PutUint64(h[32:40], uint64(lastLBA))
	le.PutUint64(h[48:56], uint64(newLast))
	le.PutUint32(h[16:20], crcAt(h))

	// Ochranný MBR má pokrýt celý disk (nejvýš 2^32−1 sektorů).
	if first[510] == 0x55 && first[511] == 0xAA && first[446+4] == 0xEE {
		size := uint64(lastLBA)
		if size > 0xFFFFFFFF {
			size = 0xFFFFFFFF
		}
		le.PutUint32(first[446+12:446+16], uint32(size))
	}

	backup = make([]byte, (entSectors+1)*gptSector)
	copy(backup, ents)
	copy(backup[entSectors*gptSector:], bh)
	return backup, (lastLBA - entSectors) * gptSector, nil
}
