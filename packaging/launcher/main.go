// WorkBuddy2API-Suite 自研桌面启动器（不依赖上游 wb-portable）。
// 职责：拉起随包 Python 运行 backend/wb_proxy.py -> 探测 /health 就绪 -> 打开浏览器 -> 托管子进程生命周期。
package main

import (
	"context"
	"fmt"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"syscall"
	"time"
)

func main() {
	exePath, err := os.Executable()
	if err != nil {
		fmt.Fprintln(os.Stderr, "无法定位可执行文件路径:", err)
		os.Exit(1)
	}
	exePath, _ = filepath.EvalSymlinks(exePath)
	root := filepath.Dir(exePath)

	port := os.Getenv("WB_PORT")
	if port == "" {
		port = "8788"
	}

	pyExe := filepath.Join(root, "python", "python.exe")
	if _, err := os.Stat(pyExe); err != nil {
		pyExe, err = exec.LookPath("python")
		if err != nil {
			fmt.Fprintln(os.Stderr, "未找到随包 python\\python.exe 或系统 Python")
			os.Exit(1)
		}
	}

	accDir := filepath.Join(root, "data", "accounts")
	usageDir := filepath.Join(root, "data", "usage")
	_ = os.MkdirAll(accDir, 0o755)
	_ = os.MkdirAll(usageDir, 0o755)

	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()

	cmd := exec.Command(pyExe, "-X", "utf8", "-u",
		filepath.Join("backend", "wb_proxy.py"),
		"--host", "127.0.0.1", "--port", port,
		"--accounts-dir", accDir, "--usage-dir", usageDir,
		"--gateway-engine", "python")
	cmd.Dir = root
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	cmd.Stdin = nil

	fmt.Printf("WorkBuddy2API-Suite 正在启动（端口 %s）...\n", port)
	if err := cmd.Start(); err != nil {
		fmt.Fprintln(os.Stderr, "子进程启动失败:", err)
		os.Exit(1)
	}

	// 后台探测就绪后自动打开浏览器
	go func() {
		client := &http.Client{Timeout: 800 * time.Millisecond}
		url := fmt.Sprintf("http://127.0.0.1:%s/", port)
		for i := 0; i < 120; i++ {
			resp, err := client.Get(url + "health")
			if err == nil {
				_ = resp.Body.Close()
				if resp.StatusCode == 200 {
					_ = exec.Command("rundll32", "url.dll,FileProtocolHandler", url).Start()
					return
				}
			}
			select {
			case <-ctx.Done():
				return
			case <-time.After(500 * time.Millisecond):
			}
		}
	}()

	done := make(chan error, 1)
	go func() { done <- cmd.Wait() }()

	select {
	case <-ctx.Done():
		fmt.Println("收到退出信号，正在停止网关子进程...")
		_ = cmd.Process.Kill()
		<-done
	case err := <-done:
		if err != nil {
			fmt.Fprintln(os.Stderr, "网关进程退出:", err)
		}
	}
}
