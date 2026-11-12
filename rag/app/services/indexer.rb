# 글 목록을 받아 검색 인덱스를 처음부터 다시 만든다.
# 글을 빈 줄 기준으로 문단 조각(Chunk)으로 나누고, 조각마다 임베딩을 계산해 저장한다.
class Indexer
  def self.rebuild(documents)
    # 중간에 Ollama가 실패하면 전부 되돌려서, 기존 인덱스가 반쯤 지워진 채로 남지 않게 한다
    Chunk.transaction do
      Chunk.delete_all

      documents.each do |document|
        paragraphs = document[:body].split(/\n\s*\n/).map(&:strip).reject(&:empty?)
        paragraphs.each do |paragraph|
          content = "[#{document[:title]}] #{paragraph}" # 제목을 붙여야 조각만 봐도 어떤 글인지 알 수 있다
          Chunk.create!(content: content, embedding: LlmClient.embed(content))
        end
      end
    end

    Chunk.count
  end
end
