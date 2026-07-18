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
```

只编译程序：

```bash
make build
```

编译并运行程序：

```bash
make run
```

也可以使用等价命令：

```bash
make all
```

程序编译完成后，可以在 UCRT64 Bash 中直接运行：

```bash
./build/demo
```

## 从 PowerShell 调用 UCRT64 Bash

在 PowerShell 中设置 UCRT64 环境，并通过 MSYS2 Bash 编译和运行：

```powershell
$env:MSYSTEM = 'UCRT64'
$env:CHERE_INVOKING = '1'
$env:MSYS2_PATH_TYPE = 'inherit'
$env:PROJECT_DIR = '<Yosys-Front-End 工程目录对应的 MSYS2 路径>'
& 'D:\tool\msys64\usr\bin\bash.exe' --login -c 'cd "$PROJECT_DIR" && export PATH=/ucrt64/bin:/usr/bin:$PATH && hash -r && make all'
```

如果只需要启动 UCRT64 Bash：

```powershell
$env:MSYSTEM = 'UCRT64'
$env:CHERE_INVOKING = '1'
$env:MSYS2_PATH_TYPE = 'inherit'
& 'D:\tool\msys64\usr\bin\bash.exe' --login
```
