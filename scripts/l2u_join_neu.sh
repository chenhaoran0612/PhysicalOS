#!/bin/sh
# Run on the L2U RK3588 through its internal SSH path or local console.
sudo python3 -I - "${SSH_CONNECTION:-}" <<'L2U_JOIN_NEU'
import getpass
import hashlib
import ipaddress
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path


def tool(*args):
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, check=True, timeout=8).stdout


def ipv4s(rows):
    addresses = []
    for row in rows.splitlines():
        fields = row.split()
        if len(fields) < 6 or fields[1:3] != ["wlan0", "inet"]:
            continue
        if {"tentative", "dadfailed", "deprecated"}.intersection(fields):
            continue
        addr = ipaddress.IPv4Interface(fields[3]).ip
        if not (addr.is_link_local or addr.is_loopback or addr.is_multicast or addr.is_reserved
                or addr.packed[0] == 0) and str(addr) not in addresses:
            addresses.append(str(addr))
    return addresses


def associated():
    link = tool("iw", "dev", "wlan0", "link")
    return link.startswith("Connected to ") and re.search(r"^\s*SSID: Neu$", link, re.M) is not None


def report_ip(authenticated):
    print("已连上 Neu，正在等候 wlan0 的 IPv4…", flush=True)
    for _ in range(20):
        if not authenticated() or not associated():
            raise RuntimeError("wlan0 已从 Neu 断开。请在遥控器上查看配网状态。")
        ips = ipv4s(tool("ip", "-o", "-4", "addr", "show", "dev", "wlan0", "scope", "global"))
        if len(ips) == 1:
            print("已连接：SSID=Neu  wlan0 IPv4=" + ips[0], flush=True)
            return
        if len(ips) > 1:
            raise RuntimeError("已连接 Neu，但 wlan0 有多个地址，请用路由器的在线租约核对：" + ", ".join(ips))
        time.sleep(2)
    raise RuntimeError("已连接 Neu，但 40 秒内 wlan0 没有可用的 IPv4。请检查 Neu 路由器的 DHCP 租约。")


def confirmed(command, net=None):
    status = dict(line.split("=", 1) for line in command("STATUS").splitlines() if "=" in line)
    return (status.get("wpa_state") == "COMPLETED" and status.get("ssid") == "Neu"
            and (net is None or status.get("id") == net))


def join_wpa(command, password, wait_assoc):
    def expect_ok(cmd):
        if command(cmd) != "OK":
            raise RuntimeError("wlan0 控制接口拒绝了操作：" + cmd.split()[0])

    data = password.encode()
    if not (8 <= len(data) <= 63):
        raise RuntimeError("请输入 8 至 63 字节的 WPA/WPA2 个人网络密码。")
    psk = hashlib.pbkdf2_hmac("sha1", data, b"Neu", 4096, 32).hex()
    profiles = command("LIST_NETWORKS").splitlines()
    if not profiles or not profiles[0].startswith("network id"):
        raise RuntimeError("无法读取 wlan0 现有网络列表。")
    priorities = [0]
    for row in profiles[1:]:
        old = row.split("\t", 1)[0]
        if old.isdecimal():
            value = command("GET_NETWORK " + old + " priority")
            if re.fullmatch(r"-?\d+", value):
                priorities.append(int(value))
    priority = max(priorities) + 1
    if priority > 2147483647:
        raise RuntimeError("现有网络已使用最高优先级；请用 GenisDog 配网。")
    net = command("ADD_NETWORK")
    if not net.isdecimal():
        raise RuntimeError("厂商服务未允许添加临时网络。")
    try:
        for setting in ('ssid "Neu"', "key_mgmt WPA-PSK", "psk " + psk,
                        "priority " + str(priority), "scan_ssid 1"):
            expect_ok("SET_NETWORK " + net + " " + setting)
        expect_ok("ENABLE_NETWORK " + net)
        expect_ok("REASSOCIATE")
        if not wait_assoc(net):
            raise RuntimeError("45 秒内没有连上 Neu。请检查密码、信号，以及路由器是否支持 WPA2 个人模式。")
    except BaseException:
        expect_ok("REMOVE_NETWORK " + net)
        raise
    return net


def wait_association(command, net):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if confirmed(command, net) and associated():
            return True
        time.sleep(1)
    return False


def try_supplicant(ssh_peer):
    # Reuse an existing station controller. Never attach a second daemon to the radio.
    for path in sorted(Path("/run").glob("wpa_supplicant*/wlan0")):
        folder, info = path.parent.lstat(), path.lstat()
        writable = folder.st_mode & stat.S_IWOTH or (folder.st_gid != 0 and folder.st_mode & stat.S_IWGRP)
        if (not stat.S_ISDIR(folder.st_mode) or folder.st_uid != 0 or writable
                or info.st_uid != 0 or not stat.S_ISSOCK(info.st_mode)):
            continue
        with tempfile.TemporaryDirectory(prefix="l2u-neu-", dir="/run") as work:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
                client.settimeout(4)
                client.bind(work + "/ctl")
                def command(msg):
                    client.send(msg.encode())
                    return client.recv(65535).decode(errors="replace").strip()
                try:
                    client.connect(str(path))
                    if command("PING") != "PONG":
                        continue
                except OSError:
                    continue
                if confirmed(command) and associated():
                    report_ip(lambda: confirmed(command))
                    return True
                if ssh_peer and re.search(r"\bdev wlan0\b", tool("ip", "route", "get", ssh_peer)):
                    raise RuntimeError("当前 SSH 正走 wlan0。请从小狗热点的内部跳板或本机终端运行，以免切网中断。")
                # getpass opens /dev/tty itself when stdin holds the pasted script.
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    try:
                        password = getpass.getpass("Neu Wi-Fi 密码（输入不显示）: ")
                    except getpass.GetPassWarning:
                        raise RuntimeError("需要可隐藏输入的终端，请用 ssh -t 登录再执行。") from None
                print("正在让 wlan0 连接 Neu…", flush=True)
                net = join_wpa(command, password, lambda n: wait_association(command, n))
                report_ip(lambda: confirmed(command, net))
                return True
    return False


def main():
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LC_ALL="C")
    if sys.platform != "linux" or not Path("/sys/class/net/wlan0").exists():
        raise RuntimeError("请在 L2U 的 robot@rk3588 终端运行。")
    if not all(shutil.which(cmd) for cmd in ("ip", "iw")):
        raise RuntimeError("板上缺少 ip 或 iw，无法验证连接。")
    peer = sys.argv[1].split() if len(sys.argv) > 1 else []
    if not try_supplicant(str(ipaddress.ip_address(peer[0])) if peer else None):
        raise RuntimeError("未找到可用的 wlan0 控制接口。请在 GenisDog 的「Wi-Fi 配网」选择 Neu；厂商服务未被改动。")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError, EOFError) as err:
        sys.exit("结果：" + str(err))
L2U_JOIN_NEU
