"""Standalone interactive demo for CYHOEDDUSS curses conversation UI."""

import time

from cyhoedduss.terminal_ui import CursesConversationUI


def main():
    ui = CursesConversationUI(status="ONLINE")

    ui.write(
        "Selamat datang di CYHOEDDUSS NEXUS UI Demo.\n"
        "Ini adalah simulasi mandiri, bukan koneksi AI sungguhan.\n"
        "Ketik /help untuk melihat perintah demo."
    )

    def on_line(line):
        command = line.strip().lower()

        if command == "/help":
            ui.write(
                "Perintah demo:\n"
                "/online  - simulasi status ONLINE\n"
                "/offline - simulasi status OFFLINE\n"
                "/stream  - simulasi teks streaming\n"
                "/long    - simulasi pesan panjang\n"
                "/help    - bantuan\n"
                "/back    - kembali/keluar dari demo"
            )
            return

        if command == "/online":
            ui.set_status("ONLINE")
            ui.write("Status demo diubah menjadi ONLINE.")
            return

        if command == "/offline":
            ui.set_status("OFFLINE")
            ui.write("Status demo diubah menjadi OFFLINE.")
            return

        if command == "/stream":
            ui.write("Simulasi respons streaming:")
            chunks = [
                "CYHOEDDUSS ",
                "NEXUS ",
                "sedang ",
                "menampilkan ",
                "teks ",
                "secara ",
                "bertahap.",
            ]
            for chunk in chunks:
                ui.write_stream(chunk)
                time.sleep(0.12)
            ui.finish_stream()
            ui.write("Streaming simulasi selesai.")
            return

        if command == "/long":
            ui.write(
                "Ini adalah pengujian teks panjang. " * 18
            )
            ui.write("Akhir pengujian teks panjang.")
            return

        ui.write("Demo menerima input: " + line)

    try:
        ui.run(on_line)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
