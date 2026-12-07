#!/usr/bin/env bash
# System readiness check for local LLMs (works on x86 laptop and Raspberry Pi)
echo "Host: $(hostname)  Arch: $(uname -m)"
grep -m1 -E 'model name|Model' /proc/cpuinfo
echo "Cores: $(nproc)"
echo "SIMD: $(grep -o -w -E 'avx|avx2|avx512f|fma|f16c|asimd|asimddp|i8mm' /proc/cpuinfo | sort -u | tr '\n' ' ')"
free -h
df -h "$HOME" | tail -1
[ -f /sys/class/thermal/thermal_zone0/temp ] && echo "Temp: $(( $(cat /sys/class/thermal/thermal_zone0/temp) / 1000 ))C"
avail_mb=$(free -m | awk '/Mem:/{print $7}')
echo
if   [ "$avail_mb" -lt 1500 ]; then echo "Available RAM ${avail_mb}MB -> only <=0.8B models (close apps!)"
elif [ "$avail_mb" -lt 3000 ]; then echo "Available RAM ${avail_mb}MB -> up to ~2B Q4 models"
elif [ "$avail_mb" -lt 6000 ]; then echo "Available RAM ${avail_mb}MB -> up to ~4B Q4 models"
else echo "Available RAM ${avail_mb}MB -> up to ~8B Q4 models (slow on Pi)"; fi
