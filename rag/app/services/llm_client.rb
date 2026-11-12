require "net/http"

# LLM 서버와 통신하는 유일한 창구.
# OpenAI 호환 API 형식을 쓰기 때문에, 코드는 그대로 두고
# 환경변수만 바꾸면 Ollama → 다른 LLM 서비스로 갈아끼울 수 있다.
class LlmClient
  BASE_URL    = ENV.fetch("LLM_BASE_URL", "http://localhost:11434/v1") # 기본값: 내 컴퓨터의 Ollama
  API_KEY     = ENV.fetch("LLM_API_KEY", "ollama")                      # Ollama는 아무 값이나 OK
  CHAT_MODEL  = ENV.fetch("CHAT_MODEL", "exaone3.5:2.4b")               # 답변을 만드는 모델
  EMBED_MODEL = ENV.fetch("EMBED_MODEL", "bge-m3")                      # 문장을 벡터로 바꾸는 모델

  # 문장 → 숫자 배열(벡터). 의미가 비슷한 문장일수록 벡터도 비슷해진다.
  def self.embed(text)
    response = request("/embeddings", model: EMBED_MODEL, input: text)
    response["data"][0]["embedding"]
  end

  # 대화 메시지 목록 → 답변 문자열
  def self.chat(messages)
    response = request("/chat/completions", model: CHAT_MODEL, messages: messages, temperature: 0.2)
    response["choices"][0]["message"]["content"]
  end

  def self.request(path, body)
    uri = URI("#{BASE_URL}#{path}")
    headers = { "Content-Type" => "application/json", "Authorization" => "Bearer #{API_KEY}" }

    response = Net::HTTP.start(uri.host, uri.port, use_ssl: uri.scheme == "https", read_timeout: 120) do |http|
      http.post(uri.path, body.to_json, headers)
    end

    raise "LLM 요청 실패 (#{response.code}): #{response.body}" unless response.is_a?(Net::HTTPSuccess)
    JSON.parse(response.body)
  end
  private_class_method :request
end
