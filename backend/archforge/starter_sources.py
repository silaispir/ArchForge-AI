"""Fixed starter templates. Only the validated default workload identifier is substituted."""

from textwrap import dedent


PYTHON = {
    "app.py": '''
        import json
        import os
        import re
        from pathlib import Path
        from fastapi import FastAPI

        app = FastAPI(title="Architecture service")


        @app.get("/health")
        def health():
            return {"status": "ok"}


        @app.get("/service")
        def service():
            service_id = os.environ.get("SERVICE_ID", "__FIRST_SERVICE__")
            if not re.fullmatch(r"svc-[a-z0-9-]+", service_id):
                raise RuntimeError("Invalid configured service identifier")
            path = Path(__file__).parent / "services" / f"{service_id}.json"
            return json.loads(path.read_text(encoding="utf-8"))
    ''',
    "tests/test_service.py": '''
        from fastapi.testclient import TestClient
        from app import app


        def test_http_contract():
            with TestClient(app) as client:
                assert client.get("/health").json() == {"status": "ok"}
                response = client.get("/service")
                assert response.status_code == 200
                assert response.json()["service_id"].startswith("svc-")
    ''',
    "requirements.txt": "fastapi>=0.115,<1\nuvicorn>=0.34,<1",
    "requirements-dev.txt": "-r requirements.txt\nhttpx>=0.28,<1\npytest>=8,<10",
    "Dockerfile": '''
        FROM python:3.13-slim
        WORKDIR /app
        ENV PYTHONDONTWRITEBYTECODE=1
        COPY requirements.txt .
        RUN pip install --no-cache-dir -r requirements.txt
        COPY app.py .
        COPY services ./services
        USER 10001:10001
        EXPOSE 8080
        CMD ["python","-m","uvicorn","app:app","--host","0.0.0.0","--port","8080"]
    ''',
}

TYPESCRIPT = {
    "package.json": '''
        {
          "name": "architecture-service",
          "version": "0.1.0",
          "private": true,
          "type": "module",
          "engines": { "node": ">=22.13.0" },
          "scripts": {
            "start": "node --experimental-strip-types src/main.ts",
            "test": "node --experimental-strip-types --test tests/service.test.ts",
            "typecheck": "tsc --noEmit"
          },
          "devDependencies": { "@types/node": "^22.0.0", "typescript": "~5.9.0" }
        }
    ''',
    "tsconfig.json": '''
        {
          "compilerOptions": {
            "target": "ES2022", "module": "NodeNext", "moduleResolution": "NodeNext",
            "strict": true, "allowImportingTsExtensions": true, "noEmit": true
          },
          "include": ["src", "tests"]
        }
    ''',
    "src/service.ts": '''
        import { createServer, type Server } from 'node:http'
        import { readFileSync } from 'node:fs'

        export function serviceServer(): Server {
          const id = process.env.SERVICE_ID ?? '__FIRST_SERVICE__'
          if (!/^svc-[a-z0-9-]+$/.test(id)) throw new Error('Invalid configured service identifier')
          const manifest = readFileSync(new URL('../services/' + id + '.json', import.meta.url), 'utf8')
          return createServer((request, response) => {
            const path = (request.url ?? '/').split('?', 1)[0]
            const found = request.method === 'GET' && (path === '/health' || path === '/service')
            response.writeHead(found ? 200 : 404, { 'content-type': 'application/json; charset=utf-8' })
            if (!found) return response.end(JSON.stringify({ detail: 'Route not found' }))
            response.end(path === '/health' ? JSON.stringify({ status: 'ok' }) : manifest)
          })
        }
    ''',
    "src/main.ts": '''
        import { serviceServer } from './service.ts'

        serviceServer().listen(8080, '0.0.0.0')
    ''',
    "tests/service.test.ts": '''
        import assert from 'node:assert/strict'
        import { test } from 'node:test'
        import type { AddressInfo } from 'node:net'
        import { serviceServer } from '../src/service.ts'

        test('health and service metadata', async () => {
          const server = serviceServer()
          await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
          try {
            const origin = 'http://127.0.0.1:' + (server.address() as AddressInfo).port
            assert.deepEqual(await (await fetch(origin + '/health')).json(), { status: 'ok' })
            const metadata = await fetch(origin + '/service')
            assert.equal(metadata.status, 200)
            assert.match((await metadata.json()).service_id, /^svc-/)
          } finally {
            await new Promise<void>((resolve, reject) => server.close(error => error ? reject(error) : resolve()))
          }
        })
    ''',
    "Dockerfile": '''
        FROM node:22-bookworm-slim
        WORKDIR /app
        COPY package.json .
        COPY src ./src
        COPY services ./services
        USER 10001:10001
        EXPOSE 8080
        CMD ["node","--experimental-strip-types","src/main.ts"]
    ''',
}

GO = {
    "go.mod": "module example.com/architecture/service\n\ngo 1.22",
    "main.go": '''
        package main

        import (
            "log"
            "net/http"
            "os"
            "path/filepath"
            "regexp"
        )

        func handler() http.Handler {
            id := os.Getenv("SERVICE_ID")
            if id == "" { id = "__FIRST_SERVICE__" }
            if !regexp.MustCompile(`^svc-[a-z0-9-]+$`).MatchString(id) { panic("invalid configured service identifier") }
            data, err := os.ReadFile(filepath.Join("services", id + ".json"))
            if err != nil { panic(err) }
            mux := http.NewServeMux()
            mux.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) {
                w.Header().Set("Content-Type", "application/json")
                w.Write([]byte(`{"status":"ok"}`))
            })
            mux.HandleFunc("GET /service", func(w http.ResponseWriter, r *http.Request) {
                w.Header().Set("Content-Type", "application/json; charset=utf-8")
                w.Write(data)
            })
            return mux
        }

        func main() { log.Fatal(http.ListenAndServe(":8080", handler())) }
    ''',
    "main_test.go": '''
        package main

        import (
            "encoding/json"
            "net/http/httptest"
            "testing"
        )

        func TestHTTPContract(t *testing.T) {
            mux := handler()
            for _, test := range []struct{ path, key, want string }{
                {"/health", "status", "ok"},
                {"/service", "service_id", "__FIRST_SERVICE__"},
            } {
                response := httptest.NewRecorder()
                mux.ServeHTTP(response, httptest.NewRequest("GET", test.path, nil))
                var data map[string]any
                if response.Code != 200 || json.Unmarshal(response.Body.Bytes(), &data) != nil || data[test.key] != test.want {
                    t.Fatalf("unexpected %s response: %s", test.path, response.Body.String())
                }
            }
        }
    ''',
    "Dockerfile": '''
        FROM golang:1.24-alpine AS build
        WORKDIR /src
        COPY go.mod main.go ./
        RUN CGO_ENABLED=0 go build -trimpath -o /service .
        FROM scratch
        WORKDIR /app
        COPY --from=build /service /app/service
        COPY services ./services
        USER 10001:10001
        EXPOSE 8080
        ENTRYPOINT ["/app/service"]
    ''',
}

JAVA = {
    "src/Main.java": '''
        import com.sun.net.httpserver.HttpServer;
        import java.io.IOException;
        import java.net.InetSocketAddress;
        import java.nio.charset.StandardCharsets;
        import java.nio.file.Files;
        import java.nio.file.Path;
        import java.util.Map;

        public class Main {
            public static HttpServer server(InetSocketAddress address) throws IOException {
                String id = System.getenv().getOrDefault("SERVICE_ID", "__FIRST_SERVICE__");
                if (!id.matches("svc-[a-z0-9-]+")) throw new IllegalArgumentException("Invalid configured service identifier");
                var routes = Map.of(
                    "/health", "{\\"status\\":\\"ok\\"}".getBytes(StandardCharsets.UTF_8),
                    "/service", Files.readAllBytes(Path.of("services", id + ".json"))
                );
                HttpServer server = HttpServer.create(address, 0);
                server.createContext("/", exchange -> {
                    byte[] body = routes.get(exchange.getRequestURI().getPath());
                    boolean found = body != null && exchange.getRequestMethod().equals("GET");
                    if (!found) body = "{}".getBytes(StandardCharsets.UTF_8);
                    exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
                    exchange.sendResponseHeaders(found ? 200 : 404, body.length);
                    try (var out = exchange.getResponseBody()) { out.write(body); }
                });
                return server;
            }

            public static void main(String[] args) throws IOException {
                server(new InetSocketAddress(8080)).start();
            }
        }
    ''',
    "tests/ServiceTest.java": '''
        import java.net.InetSocketAddress;
        import java.net.URI;
        import java.net.http.HttpClient;
        import java.net.http.HttpRequest;
        import java.net.http.HttpResponse;

        public class ServiceTest {
            public static void main(String[] args) throws Exception {
                var server = Main.server(new InetSocketAddress("127.0.0.1", 0));
                server.start();
                try {
                    var client = HttpClient.newHttpClient();
                    String origin = "http://127.0.0.1:" + server.getAddress().getPort();
                    for (String path : new String[]{"/health", "/service"}) {
                        var request = HttpRequest.newBuilder(URI.create(origin + path)).build();
                        var response = client.send(request, HttpResponse.BodyHandlers.ofString());
                        String expected = path.equals("/health") ? "\\"ok\\"" : "\\"service_id\\"";
                        if (response.statusCode() != 200 || !response.body().contains(expected)) {
                            throw new AssertionError("Unexpected response for " + path);
                        }
                    }
                } finally { server.stop(0); }
            }
        }
    ''',
    "Dockerfile": '''
        FROM eclipse-temurin:21-jdk AS build
        WORKDIR /src
        COPY src/Main.java .
        RUN javac --release 21 -d /classes Main.java
        FROM eclipse-temurin:21-jre
        WORKDIR /app
        COPY --from=build /classes ./classes
        COPY services ./services
        USER 10001:10001
        EXPOSE 8080
        CMD ["java","-cp","classes","Main"]
    ''',
}

SOURCES = {"fastapi": PYTHON, "typescript": TYPESCRIPT, "go": GO, "java": JAVA}
COMMANDS = {
    "fastapi": ("Python 3.11+", "python -m pip install -r requirements-dev.txt\npython -m pytest tests", "python -m uvicorn app:app --port 8080"),
    "typescript": ("Node.js 22.13+", "npm test\n# Optional static type check\nnpm install\nnpm run typecheck", "npm start"),
    "go": ("Go 1.22+", "go test ./...", "go run ."),
    "java": ("JDK 21+", "javac --release 21 -d classes src/Main.java tests/ServiceTest.java\njava -cp classes ServiceTest", "java -cp classes Main"),
}


def source_files(runtime: str, first_id: str) -> dict[str, str]:
    return {
        path: dedent(source).strip().replace("__FIRST_SERVICE__", first_id) + "\n"
        for path, source in SOURCES[runtime].items()
    }
