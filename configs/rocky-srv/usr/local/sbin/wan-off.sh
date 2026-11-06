#!/bin/bash
C=$(nmcli -g GENERAL.CONNECTION dev show ens4)
nmcli con mod "$C" ipv4.never-default yes ipv4.gateway "" ipv4.route-metric -1
nmcli con up "$C"
ip r
