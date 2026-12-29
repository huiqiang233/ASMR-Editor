package main
import ("fmt"; "os"; "os/exec"; "path/filepath"; "syscall"; "unsafe")
func alert(s string) {
    t,_:=syscall.UTF16PtrFromString("ASMR Editor V1.4.0"); p,_:=syscall.UTF16PtrFromString(s)
    syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW").Call(0,uintptr(unsafe.Pointer(p)),uintptr(unsafe.Pointer(t)),0x10)
}
func main(){
    exe,err:=os.Executable(); if err!=nil {alert(err.Error());return}
    root:=filepath.Dir(exe); if _,err:=os.Stat(filepath.Join(root,"runtime-ready.json"));err!=nil {alert("首次启动：请先双击 Install-Dependencies.bat，按提示确认安装官方固定依赖。程序不会自动联网。");return}; logs:=filepath.Join(root,"logs")
    if err=os.MkdirAll(logs,0755);err!=nil {alert("无法写入日志，请把整个目录解压到可写位置。\n"+err.Error());return}
    path:=filepath.Join(logs,"startup.log"); f,err:=os.Create(path);if err!=nil{alert(err.Error());return};defer f.Close()
    cmd:=exec.Command(filepath.Join(root,"runtime","python.exe"),"-I","-u",filepath.Join(root,"portable_bootstrap.py"));cmd.Dir=root;cmd.Stdout=f;cmd.Stderr=f
    cmd.SysProcAttr=&syscall.SysProcAttr{HideWindow:true,CreationFlags:0x08000000}
    if err=cmd.Run();err!=nil{fmt.Fprintln(f,err);f.Sync();alert("启动失败，请确认压缩包完整解压。\n日志: "+path)}
}
