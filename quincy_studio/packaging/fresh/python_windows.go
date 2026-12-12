// Downloads the official embeddable CPython for the Windows setup.
package main

import (
	"archive/zip"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"time"
)

const pythonURL = "https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip"
const pythonSHA = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"

func extractPython(path string, target string) error {
	archive, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer archive.Close()
	for _, entry := range archive.File {
		if entry.FileInfo().IsDir() || !entry.Mode().IsRegular() || filepath.Base(entry.Name) != entry.Name {
			return fmt.Errorf("unexpected CPython entry %q", entry.Name)
		}
		input, err := entry.Open()
		if err != nil {
			return err
		}
		output, err := os.OpenFile(filepath.Join(target, entry.Name), os.O_CREATE|os.O_WRONLY|os.O_EXCL, 0644)
		if err != nil {
			input.Close()
			return err
		}
		_, copyError := io.Copy(output, input)
		input.Close()
		closeError := output.Close()
		if copyError != nil {
			return copyError
		}
		if closeError != nil {
			return closeError
		}
	}
	return nil
}

func installPython(destination string) error {
	if _, err := os.Stat(filepath.Join(destination, "python.exe")); err == nil {
		return nil
	}
	client := &http.Client{Timeout: 3 * time.Minute}
	response, err := client.Get(pythonURL)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return fmt.Errorf("CPython download: %s", response.Status)
	}
	staging, err := os.MkdirTemp(filepath.Dir(destination), ".python-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(staging)
	file, err := os.Create(filepath.Join(staging, "python.zip"))
	if err != nil {
		return err
	}
	digest := sha256.New()
	_, copyError := io.Copy(io.MultiWriter(file, digest), io.LimitReader(response.Body, 32*1024*1024))
	closeError := file.Close()
	if copyError != nil {
		return copyError
	}
	if closeError != nil {
		return closeError
	}
	if hex.EncodeToString(digest.Sum(nil)) != pythonSHA {
		return fmt.Errorf("unexpected CPython download checksum")
	}
	target := filepath.Join(staging, "runtime")
	if err = os.Mkdir(target, 0755); err != nil {
		return err
	}
	if err = extractPython(file.Name(), target); err != nil {
		return err
	}
	return os.Rename(target, destination)
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "expected CPython destination path")
		os.Exit(2)
	}
	if err := installPython(os.Args[1]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
