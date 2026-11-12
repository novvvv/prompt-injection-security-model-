class DocumentsController < ApplicationController
  # POST /documents/sync   요청 본문: { "documents": [{ "title": "...", "body": "..." }, ...] }
  # 받은 글로 검색 인덱스를 처음부터 다시 만든다. 블로그의 bin/rails rag:sync 가 부른다
  def sync
    documents = params.expect(documents: [[:title, :body]])
    render json: { chunks: Indexer.rebuild(documents) }
  end
end
