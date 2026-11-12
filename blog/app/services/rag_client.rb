require "net/http"

# RAG 서버(../rag 폴더, 기본 3001번 포트)와 통신하는 창구.
# 블로그는 검색이나 LLM을 직접 다루지 않고, 전부 RAG 서버에 맡긴다.
class RagClient
  URL = ENV.fetch("RAG_URL", "http://localhost:3001")

  # 질문 → { "blocked" => true/false, "answer" => "...", "sources" => [...] }
  def self.chat(question)
    request("/chat", question: question)
  end

  # 글 목록을 RAG 서버로 보내 검색 인덱스를 처음부터 다시 만든다 → { "chunks" => 조각 수 }
  def self.sync(documents)
    request("/documents/sync", documents: documents)
  end

  def self.request(path, body)
    uri = URI("#{URL}#{path}")
    response = Net::HTTP.start(uri.host, uri.port, read_timeout: 300) do |http|
      http.post(uri.path, body.to_json, "Content-Type" => "application/json")
    end

    raise "RAG 서버 요청 실패 (#{response.code}): #{response.body}" unless response.is_a?(Net::HTTPSuccess)
    JSON.parse(response.body)
  end
  private_class_method :request
end
