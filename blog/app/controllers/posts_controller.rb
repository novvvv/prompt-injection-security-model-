class PostsController < ApplicationController
  # GET /  글 목록. 카테고리별로 묶고, 각 카테고리 안에서는 최신 글부터
  def index
    @sections = Post::CATEGORY_NAMES.map do |page, name|
      [name, Post.visible.where(page: page).order(created_at: :desc)]
    end
  end

  # GET /posts/:id  글 하나. 방어 대상 페이지는 찾을 수 없음(404)으로 처리한다
  def show
    @post = Post.visible.find(params[:id])
    # 오른쪽 '다른 글': 같은 카테고리의 최신 글 6개
    @others = Post.visible.where(page: @post.page).where.not(id: @post.id).order(created_at: :desc).limit(6)
  end
end
