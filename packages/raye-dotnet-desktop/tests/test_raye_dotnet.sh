#!/bin/bash
# Tests raye-dotnet with a fake dotnet and a fake runner (no SDK needed).
set -u
here=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
fail=0
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: expected [$2] got [$3]"; fail=1; fi; }

mkdir "$tmp/bin"
cat > "$tmp/bin/dotnet" <<'FAKE'
#!/bin/bash
# fake: "dotnet build PROJ ..." creates the exe where the real one would
echo "$@" > "$FAKE_LOG"
proj=$2; dir=$(dirname "$proj"); tfm=$(sed -n 's:.*<TargetFramework>\(.*\)</TargetFramework>.*:\1:p' "$proj")
mkdir -p "$dir/bin/Release/$tfm/win-x64"; : > "$dir/bin/Release/$tfm/win-x64/$(basename "$proj" .csproj).exe"
FAKE
cat > "$tmp/bin/runner" <<'FAKE'
#!/bin/bash
echo "$1" > "$FAKE_RUN"
FAKE
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH" FAKE_LOG="$tmp/log" FAKE_RUN="$tmp/run"
export RAYE_DOTNET_TEMPLATES="$here/templates" RAYE_DOTNET_RUNNER="$tmp/bin/runner"
tool="$here/raye-dotnet"
cd "$tmp"

"$tool" new winforms Hello >/dev/null; check "winforms csproj" yes "$([ -f Hello/Hello.csproj ] && echo yes)"
check "winforms tfm default" net10.0-windows "$(sed -n 's:.*<TargetFramework>\(.*\)</TargetFramework>.*:\1:p' Hello/Hello.csproj)"
check "name substituted" 0 "$(grep -c __NAME__ Hello/*.cs Hello/Hello.csproj | awk -F: '{s+=$2} END{print s+0}')"
"$tool" new wpf Wp --tfm net9.0-windows >/dev/null; check "wpf tfm" net9.0-windows "$(sed -n 's:.*<TargetFramework>\(.*\)</TargetFramework>.*:\1:p' Wp/Wp.csproj)"
check "wpf xaml" yes "$([ -f Wp/MainWindow.xaml ] && echo yes)"
"$tool" new wpf Wp >/dev/null 2>&1; check "refuses existing folder" 1 $?
"$tool" new wpf '../x' >/dev/null 2>&1; check "refuses bad name" 1 $?
"$tool" new wpf 'a b' >/dev/null 2>&1; check "refuses space in name" 1 $?
"$tool" new wpf Ok --tfm net6.0 >/dev/null 2>&1; check "refuses bad tfm" 1 $?
"$tool" new console Ok >/dev/null 2>&1; check "refuses bad kind" 1 $?

exe=$("$tool" build-windows Hello 2>/dev/null); check "build prints exe" "Hello/bin/Release/net10.0-windows/win-x64/Hello.exe" "$exe"
check "build flags" yes "$(grep -q -- '-r win-x64' "$tmp/log" && grep -q 'EnableWindowsTargeting=true' "$tmp/log" && echo yes)"
"$tool" run Wp >/dev/null 2>&1; check "run starts runner with exe" "Wp/bin/Release/net9.0-windows/win-x64/Wp.exe" "$(cat "$tmp/run")"
mkdir empty; "$tool" build-windows empty >/dev/null 2>&1; check "build without csproj fails" 1 $?
exit $fail
