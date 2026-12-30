# Sysruna / ereon

독립 Sysruna 마이크로서비스들을 표준 HTTP/MCP 계약으로 조합하는 경량 MSA 오케스트레이터 및 듀얼모드 UI(`:8085`)입니다.

[English README](./README.md) · [`llms.txt`](./llms.txt) · [`llms-full.txt`](./llms-full.txt) · [서비스 매니페스트](./manifest/sysruna-service.json) · [쇼케이스](https://www.sysruna.com/oss/ereon?lang=ko)

## 핵심 기능
- 서킷 브레이커 격리 게이트웨이 BFF(29개 등록 다운스트림 서비스 연동)
- RFC-001 4단계 모듈형 테마 팩 및 에이전트 가독형 `DESIGN.md`
- 검증자 전용 `plan.json` 및 8상태 `WorkerFsm`

## 빠른 시작
```bash
git clone https://github.com/Sysruna/ereon.git
```

## 생태계 호환성 및 라이선스
- **독립 실행 우선**: 다른 모듈 없이 단독으로 설치·실행·검증할 수 있습니다.
- **공통 계약**: Draft 2020-12 JSON Schema(`v0.2.2` 바이트 잠금) 및 RFC 9457 Problem Details 준수.
- **MSA 오케스트레이션**: [`Sysruna/ereon`](https://github.com/Sysruna/ereon) 뒤에 표준 HTTP/MCP 인터페이스로 연결됩니다.
- **라이선스 및 기여**: `Apache-2.0` (`git commit -s` DCO 1.1 서명 필수). 보안 제보: [`SECURITY.md`](./SECURITY.md) / `space@sysruna.com`.
