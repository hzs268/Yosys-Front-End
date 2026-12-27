# 使用 MSYS2 UCRT64 编译和运行

以下示例假设 MSYS2 安装在 `D:\tool\msys64`，工程名称为 `Yosys-Front-End`。
使用 `PROJECT_DIR` 变量表示工程目录。

## 在 UCRT64 终端中编译和运行

启动 UCRT64 终端：

```text
D:\tool\msys64\ucrt64.exe
```

进入工程目录并确保使用 UCRT64 工具链：

```bash
export PROJECT_DIR='<Yosys-Front-End 工程目录对应的 MSYS2 路径>'
cd "$PROJECT_DIR"
export PATH=/ucrt64/bin:/usr/bin:$PATH
hash -r
sta -version
bash script/run_synthesis.sh
```

综合需要能直接调用 OpenSTA 3.2.0 的 `sta` 命令。若 UCRT64 终端没有继承 Windows PATH，请将 `sta.exe` 所在的 bin 目录加入当前终端的 PATH，并保留配套的 DLL 和 Tcl 运行库。

默认分别输出最差的 1000 条 setup 和 hold 路径。可用以下命令调整上限，WNS、TNS 和违例端点数仍覆盖全部受约束端点。

```bash
bash script/run_synthesis.sh --paths 100 --vt rvt+lvt
```

## 从 PowerShell 调用 UCRT64 Bash

在 PowerShell 中设置 UCRT64 环境，并通过 MSYS2 Bash 运行综合和时序分析。

```powershell
$env:MSYSTEM = 'UCRT64'
$env:CHERE_INVOKING = '1'
$env:MSYS2_PATH_TYPE = 'inherit'
$env:PROJECT_DIR = '<Yosys-Front-End 工程目录对应的 MSYS2 路径>'
& 'D:\tool\msys64\usr\bin\bash.exe' --login -c 'cd "$PROJECT_DIR" && export PATH=/ucrt64/bin:/usr/bin:$PATH && hash -r && sta -version && bash script/run_synthesis.sh'
```

如果只需要启动 UCRT64 Bash：

```powershell
$env:MSYSTEM = 'UCRT64'
$env:CHERE_INVOKING = '1'
$env:MSYS2_PATH_TYPE = 'inherit'
& 'D:\tool\msys64\usr\bin\bash.exe' --login
```
