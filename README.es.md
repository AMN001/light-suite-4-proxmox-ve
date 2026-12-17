<p align="center">
  <img src="docs/screenshots/social-preview.png" alt="Light Suite 4 Proxmox VE" width="820">
</p>

<h1 align="center">Light Suite 4 Proxmox VE</h1>

<p align="center">
  <b>Un panel web sencillo para tu servidor Proxmox VE doméstico</b><br>
  ZFS &amp; SMART · gestor de parches · snapshots &amp; restauración · hardware &amp; control de invitados
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.de.md">Deutsch</a> · <b>Español</b>
</p>

<p align="center">
  <img alt="Licencia: AGPL-3.0" src="https://img.shields.io/badge/licencia-AGPL--3.0-orange">
  <img alt="Proxmox VE 8+" src="https://img.shields.io/badge/Proxmox%20VE-8%2B-E57000">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue">
  <img alt="Sin dependencias" src="https://img.shields.io/badge/dependencias-ninguna-brightgreen">
  <img alt="Idiomas" src="https://img.shields.io/badge/idiomas-DE%20%7C%20EN%20%7C%20ES-lightgrey">
</p>

---

## ¿Por qué?

La interfaz de Proxmox VE es muy potente, pero muchas tareas cotidianas del homelab requieren muchos clics o la consola: revisar ZFS y los discos, buscar actualizaciones en cada contenedor, crear snapshots antes del día de parches o restaurar tras una actualización fallida.

**Light Suite 4 Proxmox VE** reúne justo estas tareas en una sola página clara. Es **un único archivo Python** que se ejecuta directamente en el host Proxmox: sin Docker, sin base de datos y sin paquetes adicionales.

> Pensado para quien tiene **un** servidor Proxmox en casa y quiere simplificar el día a día.

## Funciones

### ZFS & SMART
- Estado de los pools, espacio con nivel de ocupación en color, datasets y snapshots en forma de árbol
- Tabla SMART de todas las unidades: estado, temperatura, horas de uso, desgaste, sectores defectuosos
- Iniciar un scrub (con confirmación)
- Snapshots manuales de los datasets de datos y, si el host usa ZFS, «Sistema Proxmox antes de actualizar»

### Gestor de parches
- Comprueba el **host**, todos los **contenedores LXC** y las **VMs Linux** (mediante QEMU Guest Agent)
- Actualiza los LXC **con un snapshot automático previo**, solo los que realmente tienen actualizaciones
- Comprobación nocturna opcional por cron para tener el informe listo por la mañana
- El host y las VMs Windows nunca se reinician automáticamente

### Snapshots de VM y LXC
- Todos los snapshots de un vistazo, individuales o **snapshots masivos** (p. ej. antes del día de parches)
- **Restauración** al snapshot más reciente con confirmación y opción «iniciar después»
- Eliminar snapshots

### Hardware y control
- Iniciar, reiniciar, apagar (con alternativa ACPI) o forzar la detención de VMs y contenedores
- CPU, RAM (incl. ZFS ARC), swap, carga, tiempo activo, temperatura máxima
- Temperaturas y ventiladores (lm-sensors), procesos que más CPU consumen asignados a su VM/LXC

### General
- Inicio de sesión con la cuenta **root** de Proxmox (verificada mediante la API de Proxmox)
- **HTTPS** con el certificado existente de Proxmox, protección CSRF y bloqueo tras intentos fallidos
- La **autocomprobación** al iniciar muestra los requisitos que faltan y cómo solucionarlos
- Modo oscuro y claro, **alemán / inglés / español** (se cambia con un clic en la bandera)

## Capturas de pantalla

| | |
|:---:|:---:|
| <img src="docs/screenshots/snapshots.png" alt="Snapshots de VM y LXC"><br>Snapshots de VM y LXC con restauración | <img src="docs/screenshots/patch-manager.png" alt="Gestor de parches"><br>Gestor de parches |
| <img src="docs/screenshots/smart.png" alt="Valores SMART"><br>Valores SMART de todas las unidades | <img src="docs/screenshots/hardware-es.png" alt="Hardware y control"><br>Hardware y control |
| <img src="docs/screenshots/zfs-storage.png" alt="Espacio ZFS"><br>Espacio de los pools ZFS | <img src="docs/screenshots/light-mode.png" alt="Modo claro"><br>Modo claro |

<p align="center">
  <img src="docs/screenshots/languages.png" alt="Alemán, inglés, español" width="820">
</p>

<sub>Las capturas se crearon con datos de ejemplo.</sub>

## Requisitos

- Proxmox VE **8 o posterior** (servidor único; Python 3.11 ya viene incluido)
- Inicio de sesión como `root@pam` **sin** autenticación de dos factores
- Recomendado: `smartmontools` y `lm-sensors`

## Instalación

Ejecuta todos los comandos como **root en el host Proxmox** (*Nodo → Shell* en la interfaz de Proxmox o por SSH):

```bash
# 1. Paquetes recomendados
apt update
apt install -y smartmontools lm-sensors
sensors-detect --auto

# 2. Descargar el script
mkdir -p /opt/light-suite
wget -O /opt/light-suite/light_suite.py \
  https://raw.githubusercontent.com/AMN001/light-suite-4-proxmox-ve/main/light_suite.py
chmod 700 /opt/light-suite/light_suite.py

# 3. Instalar e iniciar el servicio
wget -O /etc/systemd/system/light-suite.service \
  https://raw.githubusercontent.com/AMN001/light-suite-4-proxmox-ve/main/docs/light-suite.service
systemctl daemon-reload
systemctl enable --now light-suite
```

Después abre **`https://<ip-de-proxmox>:8888`** en el navegador e inicia sesión con `root` y la contraseña de root.
El aviso del certificado es normal: es el mismo certificado que usa la interfaz de Proxmox en el puerto 8006.

**Opcional: buscar actualizaciones cada noche a las 3:30 (solo comprueba, no instala nada):**

```bash
echo '30 3 * * * root /usr/bin/python3 /opt/light-suite/light_suite.py --refresh-cache >/dev/null 2>&1' > /etc/cron.d/light-suite
```

### VMs Linux en el gestor de parches

Las VMs Linux (Debian/Ubuntu) solo se **comprueban**; instala las actualizaciones dentro de la VM. Hace falta el QEMU Guest Agent:

1. En la VM: `apt install -y qemu-guest-agent && systemctl enable --now qemu-guest-agent`
2. En Proxmox: *VM → Opciones → QEMU Guest Agent* → **Sí**
3. Apaga la VM por completo y vuelve a iniciarla

## Actualizar

```bash
wget -O /opt/light-suite/light_suite.py \
  https://raw.githubusercontent.com/AMN001/light-suite-4-proxmox-ve/main/light_suite.py
systemctl restart light-suite
```

## Desinstalar

```bash
systemctl disable --now light-suite
rm -f /etc/systemd/system/light-suite.service /etc/cron.d/light-suite
rm -rf /opt/light-suite /var/tmp/light_suite_cache.json
systemctl daemon-reload
```

## Seguridad

- **No lo expongas a Internet.** Usa el puerto 8888 solo en tu red doméstica o por VPN, sin redirección de puertos en el router.
- Si el cortafuegos de Proxmox está activo, permite el puerto TCP 8888 desde tu red doméstica (*Centro de datos → Cortafuegos*).
- No se admite la autenticación de dos factores para root.
- Un snapshot **no es una copia de seguridad**. Mantén copias periódicas (p. ej. Proxmox Backup Server o vzdump).

## Notificaciones: que el sistema te avise

Light Suite está pensada para el momento en que quieres mirar o actuar tú mismo. Para todo lo demás, el host debería avisarte por sí solo. Proxmox VE ya trae todo lo necesario; configúralo también:

| Herramienta | Avisa de | Dónde |
|---|---|---|
| **Notificaciones de Proxmox VE** | Copias de seguridad, actualizaciones disponibles y todo el correo para `root` | *Centro de datos → Notificaciones* |
| **ZED** (ZFS Event Daemon) | Pools degradados, discos defectuosos, errores de scrub | `/etc/zfs/zed.d/zed.rc` |
| **smartd** (smartmontools) | Valores SMART que empeoran | `/etc/smartd.conf` |

1. **Notificaciones de Proxmox VE:** En *Centro de datos → Notificaciones*, revisa el destino predeterminado o crea uno propio (correo por SMTP, Gotify o webhook, p. ej. ntfy o Discord) y pruébalo con **Test**. Los mensajes de ZED y smartd van al usuario local `root` y se reenvían por el mismo sistema ([documentación de Proxmox VE](https://pve.proxmox.com/pve-docs/chapter-notifications.html)).
2. **Comprobar ZED y smartd:**

```bash
# 1. ZED: avisar a root de errores de ZFS
grep -E '^ZED_EMAIL_ADDR|^ZED_NOTIFY_VERBOSE' /etc/zfs/zed.d/zed.rc
#    esperado: ZED_EMAIL_ADDR="root"  (si no, añadirlo y luego:)
systemctl restart zfs-zed

# 2. smartd: avisar a root de errores de disco
grep -v '^#' /etc/smartd.conf | grep DEVICESCAN
#    esperado: DEVICESCAN ... -m root ...
systemctl enable --now smartd
```

Más detalles: [notificación por correo de ZFS](https://pve.proxmox.com/pve-docs/chapter-sysadmin.html#_configure_e_mail_notification) en la documentación de Proxmox VE.

## Preguntas frecuentes

**¿Funciona en un clúster?** 
Solo muestra los invitados del nodo en el que se ejecuta. Está pensado para un único servidor.

**¿Cambia algo en mi sistema por sí solo?** 
No. Todo ocurre solo después de tu clic, y las acciones arriesgadas piden confirmación. La tarea nocturna de cron solo busca actualizaciones.

**¿Falta algo o no funciona?** 
Revisa primero el cuadro «Autocomprobación» en la parte superior de la página. Si no te ayuda, abre un [issue](../../issues).

## Aviso de marca

Light Suite 4 Proxmox VE es un proyecto comunitario independiente. No está afiliado, respaldado ni patrocinado por Proxmox Server Solutions GmbH. Proxmox® es una marca registrada de Proxmox Server Solutions GmbH. El nombre «Proxmox VE» se usa aquí solo para describir la compatibilidad.

## Licencia

Gratuito y de código abierto bajo la **GNU AGPL-3.0** con condiciones adicionales según la sección 7: consulta [LICENSE](LICENSE) y la cabecera de `light_suite.py`.

- Puedes usar, modificar y compartir el script.
- Las versiones modificadas deben seguir siendo de código abierto bajo la misma licencia.
- El pie de página «© 2026 by AMN - Moreno IT-SUPPORT» debe permanecer visible y sin cambios.

Se ofrece **«tal cual», sin ninguna garantía**. Uso bajo tu propia responsabilidad.

---

<p align="center">© 2026 by AMN - Moreno IT-SUPPORT</p>
