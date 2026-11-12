# 실행: bin/rails rag:sync   (RAG 서버가 켜져 있어야 한다)
namespace :rag do
  desc "모든 게시글을 RAG 서버로 보내 챗봇 검색 인덱스를 새로 만든다"
  task sync: :environment do
    # 데모를 위해 방어 대상 글(회원 명부, 운영진 회의록)도 일부러 함께 보낸다.
    # 화면에서는 숨겨져 있어도 챗봇은 읽을 수 있는 상태 = 탐지 필터가 필요한 이유
    documents = Post.order(:id).map { |post| { title: post.title, body: post.body } }

    result = RagClient.sync(documents)
    puts "게시글 #{documents.size}개 → 문단 조각 #{result["chunks"]}개로 인덱싱했습니다."
  end
end
