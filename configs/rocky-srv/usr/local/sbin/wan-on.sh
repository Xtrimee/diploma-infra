#!/bin/bash
C=$(nmcli -g GENERAL.CONNECTION dev show ens4)
nmcli con mod "$C" ipv4.gateway 192.168.178.2 ipv4.never-default no ipv4.route-metric 50
nmcli con up "$C"
ip r
