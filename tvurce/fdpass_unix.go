//go:build darwin || linux

package main

import (
	"bytes"
	"fmt"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"syscall"
)

// openViaHelper požádá pomocný program o otevření souboru a převezme od něj otevřený
// popisovač přes unixový socket (SCM_RIGHTS). Na macOS je pomocníkem /usr/libexec/authopen
// (podepsaný Applem): tam, kde macOS nepustí k surovému disku náš vlastní proces, systémovému
// nástroji to dovolí. Volání je shodné s `authopen -stdoutpipe -o <příznaky> <soubor>`.
func openViaHelper(helper, path string, flag int) (*os.File, error) {
	syscall.ForkLock.RLock()
	fds, err := syscall.Socketpair(syscall.AF_UNIX, syscall.SOCK_STREAM, 0)
	if err == nil {
		syscall.CloseOnExec(fds[0])
		syscall.CloseOnExec(fds[1])
	}
	syscall.ForkLock.RUnlock()
	if err != nil {
		return nil, err
	}
	defer syscall.Close(fds[0])
	child := os.NewFile(uintptr(fds[1]), "pomocnik-stdout")

	var stderr bytes.Buffer
	cmd := exec.Command(helper, "-stdoutpipe", "-o", strconv.Itoa(flag), path)
	cmd.Stdout = child
	cmd.Stderr = &stderr
	if err := cmd.Start(); err != nil {
		child.Close()
		return nil, err
	}
	// Náš konec dětského socketu zavřít hned, ať přijde konec souboru, až pomocník skončí.
	child.Close()

	buf := make([]byte, 16)
	oob := make([]byte, syscall.CmsgSpace(4))
	var oobn int
	for {
		_, oobn, _, _, err = syscall.Recvmsg(fds[0], buf, oob, 0)
		if err != syscall.EINTR {
			break
		}
	}
	waitErr := cmd.Wait()

	var got *os.File
	if err == nil {
		if msgs, perr := syscall.ParseSocketControlMessage(oob[:oobn]); perr == nil {
			for i := range msgs {
				if rights, rerr := syscall.ParseUnixRights(&msgs[i]); rerr == nil && len(rights) > 0 {
					got = os.NewFile(uintptr(rights[0]), path)
					break
				}
			}
		}
	}
	if got != nil {
		return got, nil
	}
	reason := strings.TrimSpace(stderr.String())
	if reason == "" && waitErr != nil {
		reason = waitErr.Error()
	}
	if reason == "" && err != nil {
		reason = err.Error()
	}
	if reason == "" {
		reason = "nevrátil otevřený soubor"
	}
	return nil, fmt.Errorf("%s: %s", helper, reason)
}

// dupFile vrátí nezávislý popisovač na tentýž otevřený soubor (zavření jednoho druhý neruší).
func dupFile(f *os.File) (*os.File, error) {
	fd, err := syscall.Dup(int(f.Fd()))
	if err != nil {
		return nil, err
	}
	syscall.CloseOnExec(fd)
	return os.NewFile(uintptr(fd), f.Name()), nil
}
