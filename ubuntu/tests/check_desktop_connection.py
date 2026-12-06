#!/usr/bin/env python3
"""Verify authenticated noVNC transport and a real RFB framebuffer, without dependencies.

Usage: PASSWORD=... python3 check_desktop_connection.py https://desktop.example
Credentials are read from the environment, never printed or placed in the URL.
"""

import base64
import hashlib
import os
import secrets
import socket
import ssl
import struct
import sys
from urllib.parse import urlsplit


def read_exact(connection, length):
    result = bytearray()
    while len(result) < length:
        chunk = connection.recv(length - len(result))
        if not chunk:
            raise RuntimeError('Desktop connection closed before the framebuffer arrived')
        result.extend(chunk)
    return bytes(result)


class DesktopConnection:
    def __init__(self, address):
        url = urlsplit(address)
        if url.scheme not in {'http', 'https'} or not url.hostname or url.username:
            raise ValueError('Provide an HTTP(S) URL without credentials')
        self.socket = socket.create_connection((url.hostname, url.port or (443 if url.scheme == 'https' else 80)), 30)
        if url.scheme == 'https':
            self.socket = ssl.create_default_context().wrap_socket(self.socket, server_hostname=url.hostname)
        self.pending = bytearray()
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        credentials = base64.b64encode((os.environ.get('CUSTOM_USER', 'admin') + ':' + os.environ['PASSWORD']).encode()).decode()
        self.socket.sendall((f'GET /websockify HTTP/1.1\r\nHost: {url.netloc}\r\n'
                            f'Origin: {url.scheme}://{url.netloc}\r\n'
                            'Upgrade: websocket\r\nConnection: Upgrade\r\n'
                            f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n'
                            f'Sec-WebSocket-Protocol: binary\r\nAuthorization: Basic {credentials}\r\n\r\n').encode())
        headers = bytearray()
        while not headers.endswith(b'\r\n\r\n'):
            if len(headers) > 16384:
                raise RuntimeError('Oversized WebSocket response headers')
            headers.extend(read_exact(self.socket, 1))
        if not headers.split(b'\r\n', 1)[0].startswith(b'HTTP/1.1 101 '):
            raise RuntimeError('Authenticated WebSocket upgrade failed')
        response_headers = dict(line.split(b':', 1) for line in bytes(headers).split(b'\r\n')[1:] if b':' in line)
        response_headers = {name.lower(): value.strip() for name, value in response_headers.items()}
        expected = base64.b64encode(hashlib.sha1((key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest())
        if response_headers.get(b'sec-websocket-accept') != expected:
            raise RuntimeError('Invalid WebSocket accept header')

    def send(self, payload, opcode=2):
        mask = secrets.token_bytes(4)
        length = len(payload)
        header = bytes([0x80 | opcode, 0x80 | (length if length < 126 else 126)])
        if length >= 126:
            header += struct.pack('>H', length)
        self.socket.sendall(header + mask + bytes(value ^ mask[index % 4] for index, value in enumerate(payload)))

    def read(self, length):
        while len(self.pending) < length:
            first, second = read_exact(self.socket, 2)
            size = second & 127
            if size == 126:
                size = struct.unpack('>H', read_exact(self.socket, 2))[0]
            elif size == 127:
                size = struct.unpack('>Q', read_exact(self.socket, 8))[0]
            if size > 32 * 1024 * 1024 or second & 128:
                raise RuntimeError('Invalid server WebSocket frame')
            payload = read_exact(self.socket, size)
            opcode = first & 15
            if opcode in {0, 2}:
                self.pending.extend(payload)
            elif opcode == 9:
                self.send(payload, opcode=10)
            elif opcode != 10:
                raise RuntimeError('Unexpected WebSocket message')
        result = bytes(self.pending[:length])
        del self.pending[:length]
        return result

    def close(self):
        self.socket.close()


def check_desktop(address):
    desktop = DesktopConnection(address)
    try:
        if desktop.read(12) != b'RFB 003.008\n':
            raise RuntimeError('Unsupported RFB protocol')
        desktop.send(b'RFB 003.008\n')
        security_types = desktop.read(desktop.read(1)[0])
        if 1 not in security_types:
            raise RuntimeError('Private RFB server did not offer the expected transport')
        desktop.send(b'\x01')
        if desktop.read(4) != b'\x00\x00\x00\x00':
            raise RuntimeError('RFB security handshake failed')
        desktop.send(b'\x01')  # Shared session: never disconnect an existing client.
        width, height = struct.unpack('>HH', desktop.read(4))
        desktop.read(16)  # Server pixel format; request a known format below.
        name_length = struct.unpack('>I', desktop.read(4))[0]
        if not (0 < width <= 2560 and 0 < height <= 1440 and name_length <= 4096):
            raise RuntimeError('Invalid desktop dimensions or name length')
        desktop.read(name_length)
        desktop.send(b'\x00\x00\x00\x00' + struct.pack('>BBBBHHHBBBxxx', 32, 24, 0, 1, 255, 255, 255, 16, 8, 0))
        desktop.send(b'\x02\x00\x00\x01' + struct.pack('>i', 0))  # Raw pixels.
        desktop.send(b'\x03\x00' + struct.pack('>HHHH', 0, 0, width, height))
        for _ in range(20):
            message = desktop.read(1)[0]
            if message == 2:  # Bell.
                continue
            if message == 3:  # Clipboard: discard, never print its contents.
                desktop.read(3)
                size = struct.unpack('>I', desktop.read(4))[0]
                if size > 1024 * 1024:
                    raise RuntimeError('Oversized clipboard message')
                desktop.read(size)
                continue
            if message != 0:
                raise RuntimeError('Unexpected RFB server message')
            desktop.read(1)
            rectangles = struct.unpack('>H', desktop.read(2))[0]
            pixels = 0
            digest = hashlib.sha256()
            for _ in range(rectangles):
                x, y, rect_width, rect_height, encoding = struct.unpack('>HHHHi', desktop.read(12))
                if encoding != 0 or x + rect_width > width or y + rect_height > height:
                    raise RuntimeError('Unexpected framebuffer rectangle')
                digest.update(desktop.read(rect_width * rect_height * 4))
                pixels += rect_width * rect_height
            if pixels:
                print(f'Desktop connected: authenticated WebSocket, RFB 3.8, {width}x{height}, {pixels} pixels received, SHA256 {digest.hexdigest()}')
                return
        raise RuntimeError('No framebuffer pixels received')
    finally:
        desktop.close()


if __name__ == '__main__':
    check_desktop(sys.argv[1])
