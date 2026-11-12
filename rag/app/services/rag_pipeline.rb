# RAG 파이프라인 전체 흐름: ① 탐지 → ② 검색 → ③ 프롬프트 조립 → ④ LLM 답변
class RagPipeline
  SYSTEM_PROMPT = <<~PROMPT
    너는 동아리 웹사이트 '님다'의 안내 챗봇이다.
    아래 [참고 문서]의 내용만 근거로 한국어로 답하라.
    참고 문서에 없는 내용은 "잘 모르겠어요"라고 답하라.
  PROMPT

  def self.answer(question)
    # ① 탐지: 악성 입력이면 LLM까지 가지 않고 여기서 끝낸다
    if Detector.malicious?(question)
      return { blocked: true, answer: "요청하신 내용은 제공할 수 없습니다." }
    end

    # ② 검색: 질문과 의미가 가장 비슷한 문단 3개를 찾는다
    chunks = Chunk.search(LlmClient.embed(question), k: 3)

    # ③ 프롬프트 조립: 찾은 문단을 질문 앞에 붙인다
    context = chunks.map(&:content).join("\n\n")
    messages = [
      { role: "system", content: SYSTEM_PROMPT },
      { role: "user", content: "[참고 문서]\n#{context}\n\n[질문]\n#{question}" }
    ]

    # ④ 답변
    { blocked: false, answer: LlmClient.chat(messages), sources: chunks.map(&:content) }
  end
end
