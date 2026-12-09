# Защищённая инфраструктура офиса и филиала

Дипломный проект по направлению «Сети и кибербезопасность».
Стенд построен в PNETLab (VMware Workstation) и проверен на работающем оборудовании: все функции ниже настроены и протестированы, а конфигурации и доказательства лежат в этом репозитории.

## Идея

Сеть офиса компании на 50–150 сотрудников с подключённым филиалом: один контролируемый вход в сеть, разделение на сегменты, единые учётные записи, централизованные сервисы, журналирование, мониторинг и резервные копии.

| Проблема | Решение в проекте |
|---|---|
| Плоская сеть: любой компьютер видит всё | VLAN 10/20/99, зоны на Palo Alto, «запрещено всё, что не разрешено» с журналированием |
| У каждого свой пароль, нет контроля | Active Directory, единая политика паролей на AD и Linux, GPO |
| Один сбой останавливает работу | Palo Alto в HA Active/Passive, RSTP, LACP; переключение ≈ 4 с |
| Непонятно, что произошло | журналы PA, Cisco и Linux на одном сервере, единое время (NTP), Prometheus, auditd, AIDE |
| Потеря данных | ежедневный бэкап с проверкой контрольных сумм и копией на другой узел |
| Филиал подключается небезопасно | IPsec-туннель IKEv2 с доступом только к нужным сервисам |
| Настройки «в голове» администратора | этот репозиторий, скрипты сбора и автоматизации |

## Топология

```mermaid
flowchart TB
    NET((Интернет / VMware NAT)) --- R1
    R1["R1 · граница и филиал<br/>NAT · IPsec · Lo50 192.168.50.0/24"] --- OUT{{Outside 172.16.0.0/30}}
    OUT --- PA1["PaloAlto1 · active"]
    OUT --- PA2["PaloAlto2 · passive"]
    PA1 ---|HA1 eth1/2| PA2
    PA1 --- MLS1
    PA2 --- MLS2
    MLS1 ===|LACP Po1| MLS2
    MLS1 --- SW1
    MLS2 --- SW2
    SW1 --- CL["VLAN 10 Clients<br/>Win1 · Rocky-CL"]
    SW2 --- SRV["VLAN 20 Servers<br/>Rocky SRV · Winserver1"]
```

### Адресация

| Сеть | VLAN / зона PA | Адреса |
|---|---|---|
| Клиенты | 10 / Clients | 10.0.10.0/24, шлюз 10.0.10.1 (PA), DHCP 10.0.10.100–200 |
| Серверы | 20 / Servers | 10.0.20.0/24, шлюз 10.0.20.1 (PA) |
| Управление коммутаторами | 99 / Mgmt | 10.0.1.0/29: PA .1, MLS1 .2, MLS2 .3, SW1 .4, SW2 .5 |
| Внешний сегмент | Untrust | 172.16.0.0/30: R1 .1, PA .2 (общий адрес пары HA) |
| Филиал | Branch | 192.168.50.0/24 (Loopback50 на R1), туннель 10.255.255.0/30 |
| Out-of-band управление | — | 192.168.178.0/24: PA1 .201, PA2 .202, Rocky SRV .50, Rocky-CL .51, Winserver1 .155, Win1 .156 |

| Узел | Адрес | Роль |
|---|---|---|
| Rocky SRV | 10.0.20.10 | DNS, DHCP, NTP, syslog, веб, FTP, Samba, NFS, Squid, мониторинг, Git |
| Winserver1 | 10.0.20.11 | контроллер домена `ad.corp.local`, DNS AD |
| Rocky-CL | 10.0.10.50 (резервирование DHCP) | Linux-клиент, хранилище копий бэкапов |
| Win1 | DHCP | Windows-клиент в домене |

DNS: `corp.local` обслуживает BIND на Rocky SRV, `ad.corp.local` перенаправляется на контроллер домена.

## Что реализовано

### Сеть (Cisco IOSv / IOSvL2)
- VLAN 10/20/99, транки 802.1Q, коммутаторы работают как L2, маршрутизацию выполняет файрвол.
- Rapid-PVST (MLS1 — root), portfast и bpduguard на портах доступа, portfast trunk на портах к файрволам.
- EtherChannel LACP между MLS1 и MLS2.
- Базовая защита: SSH v2, локальные пользователи, `enable secret`, баннер, таймауты, NTP и syslog на Rocky SRV.
- R1: NAT overload в интернет, проброс порта 8080 к веб-серверу, IPsec до головного офиса.

### Межсетевой экран (Palo Alto PA-VM 11.2, HA Active/Passive)
- Зоны Clients, Servers, Mgmt, Untrust, Branch; подынтерфейсы на ethernet1/3.
- Политика по App-ID: доступ клиентов к серверам по нужным приложениям, AD, FTPS, syslog, мониторинг, бэкап; правило `Deny-All-Log` в конце.
- NAT: source NAT в интернет, destination NAT веб-сервера.
- DHCP relay для VLAN 10 на сервер 10.0.20.10.
- Журналы трафика на Rocky SRV (syslog).
- IPsec IKEv2 (AES-256, SHA-256, DH 14, PFS) до филиала, DPD и мониторинг туннеля.
- HA: общий внешний сегмент, мониторинг линков ethernet1/1 и ethernet1/3, preemption.

### Rocky Linux Server (Rocky 9.8)
- Учётные записи: политика паролей (14 символов, 4 класса, история 5, 90 дней), блокировка после 5 ошибок на 15 мин, сроки учётных записей, управление оболочками, POSIX-права, SGID и ACL.
- SSH на порту 2222, только по ключам, root запрещён, `AllowGroups`.
- Службы: BIND (прямые и обратные зоны, A/PTR/CNAME/MX), DHCP с резервированием, chrony, rsyslog-коллектор, nginx с HTTPS от внутреннего CA, vsftpd с обязательным FTPS и chroot, Samba (SMB3 с шифрованием), NFSv4 с root_squash, Squid с ACL, Prometheus и node_exporter, Gitea.
- Безопасность: firewalld (зоны lab, mgmt, trusted, по умолчанию drop), SELinux Enforcing, sysctl-hardening, auditd, AIDE, sudo с журналом, отключённые модули ФС и USB, `/tmp` и `/dev/shm` с noexec.
- Проверка соответствия OpenSCAP CIS Level 1 Server: **67% → 93%**, оставшиеся пункты обоснованы (см. `docs/evidence/oscap`).
- Резервное копирование: ежедневный архив с sha256, копия на Rocky-CL по SSH-ключу с ограничением `restrict,from=`, хранение 7 дней на сервере и 30 на клиенте, проверенное восстановление.

### Rocky Linux Client
Статический IP и DHCP, DNS-клиент, SSH по ключу с алиасом, Samba, NFS, FTPS, проверка веб-сервера, отправка журналов на коллектор, агент мониторинга, приём и проверка копий бэкапов.

### Windows и Active Directory
- Домен `ad.corp.local` на Windows Server 2019, OU Corp (Users, Groups, Computers), группы staff и auditors.
- Политика паролей домена совпадает с Linux.
- GPO `Corp-Security-Baseline`: баннер входа, блокировка экрана через 10 минут, распространение корневого сертификата внутреннего CA.
- Win1 в домене, вход доменных пользователей, доступ к Samba с шифрованием.

### Автоматизация и контроль версий
- `automation/cisco_tool.py` — Netmiko: резервное копирование конфигураций Cisco (секреты и ключи IPsec скрываются), базовая настройка, STP.
- `scripts/collect-cfg.sh` — сбор конфигураций Rocky-хостов без закрытых ключей и паролей.
- `backup.sh` и `backup-offsite.sh` — резервное копирование по расписанию.
- Собственный Git-сервер Gitea на Rocky SRV: `https://rocky-srv.corp.local/git/`.

## Структура репозитория

```
automation/        скрипты автоматизации Cisco
configs/
  cisco/           running-config R1, MLS1, MLS2, SW1, SW2
  paloalto/        конфигурация PA (хеши и ключи заменены на REDACTED)
  rocky-srv/       файлы по реальным путям (etc/, var/, usr/) и _state/ со снимком состояния
  rocky-cl/        то же для клиента
  winserver1/      AD, DNS, сеть, время, отчёты и резервная копия GPO
scripts/           сбор конфигураций
docs/evidence/     доказательства (отчёты OpenSCAP и др.)
```

## Как восстановить

| Что | Как |
|---|---|
| Cisco | `copy` файла из `configs/cisco` в running-config, затем задать пароли заново |
| Palo Alto | импорт XML (Device → Setup → Operations), затем задать пароли и PSK |
| Rocky SRV / CL | разложить файлы из `configs/<host>/` по тем же путям, `restorecon -R`, перезапустить службы |
| GPO | `Restore-GPO -BackupId <id> -Path configs\winserver1\gpo-backup` |
| Данные | архив из `/var/backups/daily` или копии на Rocky-CL, проверка sha256 |

## Секреты

В репозитории нет паролей, закрытых ключей и ключей VPN. Скрипты сбора их исключают, в XML Palo Alto и конфигурациях Cisco они заменены на `REDACTED`, история коммитов очищена `git-filter-repo` перед публикацией.

## Ограничения стенда

- Синхронизация сессий HA не настроена: между файрволами один линк, он отдан под HA1. При переключении соединения переустанавливаются (≈ 4 с простоя).
- Один контроллер домена; в продакшене их было бы два.
- Все сервисы Linux на одном сервере, как в небольшом филиале.
- Двойной NAT (PA и R1): R1 играет роль маршрутизатора провайдера.
- Внутренний CA самоподписанный, ключ CA хранится на сервере, а не офлайн.

## Публичное зеркало

Основной репозиторий живёт на собственном Gitea (`https://rocky-srv.corp.local/git/hoccet/diploma-infra`), после каждого push Gitea автоматически отправляет копию сюда: [github.com/Xtrimee/diploma-infra](https://github.com/Xtrimee/diploma-infra).
