"""PageRank implementation for researcher influence scoring."""

import numpy as np
from scipy import sparse

from ..storage.database import Database


class PageRankCalculator:
    """Calculator for PageRank scores on the researcher follow graph."""

    def __init__(
        self,
        db: Database,
        damping: float = 0.85,
        max_iterations: int = 100,
        tolerance: float = 1e-6,
    ):
        """Initialize the PageRank calculator.

        Args:
            db: Database instance
            damping: Damping factor (probability of following a link)
            max_iterations: Maximum iterations for convergence
            tolerance: Convergence tolerance
        """
        self.db = db
        self.damping = damping
        self.max_iterations = max_iterations
        self.tolerance = tolerance

    def calculate(self) -> dict[int, float]:
        """Calculate PageRank scores for all researchers.

        Returns:
            Dict mapping researcher ID to PageRank score
        """
        researchers = self.db.get_all_researchers()
        edges = self.db.get_follow_graph()

        if not researchers or not edges:
            return {}

        # Create node index mapping
        node_ids = [r.id for r in researchers if r.id]
        n = len(node_ids)

        if n == 0:
            return {}

        id_to_idx = {node_id: idx for idx, node_id in enumerate(node_ids)}

        # Build sparse adjacency matrix
        # Edge from i to j means i follows j
        # For PageRank, we want to follow the "authority" direction
        # So we transpose: if i follows j, j gets credit
        row_indices = []
        col_indices = []
        data = []

        out_degree = {}
        for follower_id, followed_id in edges:
            if follower_id in id_to_idx and followed_id in id_to_idx:
                out_degree[follower_id] = out_degree.get(follower_id, 0) + 1

        for follower_id, followed_id in edges:
            if follower_id not in id_to_idx or followed_id not in id_to_idx:
                continue

            i = id_to_idx[follower_id]
            j = id_to_idx[followed_id]
            deg = out_degree.get(follower_id, 1)

            # Column-stochastic: column j receives from row i
            # We want: j gets 1/out_degree(i) of i's rank
            row_indices.append(j)
            col_indices.append(i)
            data.append(1.0 / deg)

        if not data:
            # No edges, return uniform distribution
            uniform = 1.0 / n
            return {node_id: uniform for node_id in node_ids}

        # Create sparse matrix
        M = sparse.csr_matrix(
            (data, (row_indices, col_indices)),
            shape=(n, n),
        )

        # Handle dangling nodes (no outgoing edges)
        col_sums = np.array(M.sum(axis=0)).flatten()
        dangling_nodes = np.where(col_sums == 0)[0]

        # Power iteration
        rank = np.ones(n) / n  # Initial uniform distribution
        teleport = np.ones(n) / n  # Teleportation vector

        for iteration in range(self.max_iterations):
            prev_rank = rank.copy()

            # Standard PageRank update
            rank = self.damping * (M @ rank)

            # Handle dangling nodes
            dangling_sum = prev_rank[dangling_nodes].sum() if len(dangling_nodes) > 0 else 0
            rank += self.damping * dangling_sum / n

            # Teleportation
            rank += (1 - self.damping) * teleport

            # Check convergence
            diff = np.abs(rank - prev_rank).sum()
            if diff < self.tolerance:
                break

        # Normalize to [0, 1]
        if rank.max() > 0:
            rank = rank / rank.max()

        return {node_ids[i]: float(rank[i]) for i in range(n)}

    def calculate_personalized(
        self,
        seed_ids: list[int],
        weight: float = 0.5,
    ) -> dict[int, float]:
        """Calculate personalized PageRank biased toward seed nodes.

        Args:
            seed_ids: IDs of seed researchers to bias toward
            weight: Weight given to seed nodes in teleportation

        Returns:
            Dict mapping researcher ID to PageRank score
        """
        researchers = self.db.get_all_researchers()
        edges = self.db.get_follow_graph()

        if not researchers or not edges:
            return {}

        node_ids = [r.id for r in researchers if r.id]
        n = len(node_ids)

        if n == 0:
            return {}

        id_to_idx = {node_id: idx for idx, node_id in enumerate(node_ids)}

        # Build sparse adjacency matrix (same as standard PageRank)
        row_indices = []
        col_indices = []
        data = []

        out_degree = {}
        for follower_id, followed_id in edges:
            if follower_id in id_to_idx and followed_id in id_to_idx:
                out_degree[follower_id] = out_degree.get(follower_id, 0) + 1

        for follower_id, followed_id in edges:
            if follower_id not in id_to_idx or followed_id not in id_to_idx:
                continue

            i = id_to_idx[follower_id]
            j = id_to_idx[followed_id]
            deg = out_degree.get(follower_id, 1)

            row_indices.append(j)
            col_indices.append(i)
            data.append(1.0 / deg)

        if not data:
            uniform = 1.0 / n
            return {node_id: uniform for node_id in node_ids}

        M = sparse.csr_matrix(
            (data, (row_indices, col_indices)),
            shape=(n, n),
        )

        col_sums = np.array(M.sum(axis=0)).flatten()
        dangling_nodes = np.where(col_sums == 0)[0]

        # Create personalized teleportation vector
        teleport = np.ones(n) * (1 - weight) / n
        seed_indices = [id_to_idx[sid] for sid in seed_ids if sid in id_to_idx]
        if seed_indices:
            seed_weight = weight / len(seed_indices)
            for idx in seed_indices:
                teleport[idx] += seed_weight

        # Power iteration
        rank = teleport.copy()

        for iteration in range(self.max_iterations):
            prev_rank = rank.copy()

            rank = self.damping * (M @ rank)

            dangling_sum = prev_rank[dangling_nodes].sum() if len(dangling_nodes) > 0 else 0
            rank += self.damping * dangling_sum * teleport

            rank += (1 - self.damping) * teleport

            diff = np.abs(rank - prev_rank).sum()
            if diff < self.tolerance:
                break

        if rank.max() > 0:
            rank = rank / rank.max()

        return {node_ids[i]: float(rank[i]) for i in range(n)}

    def update_researcher_scores(self) -> int:
        """Calculate PageRank and update researcher records.

        Returns:
            Number of researchers updated
        """
        scores = self.calculate()

        if not scores:
            return 0

        researchers = self.db.get_all_researchers()
        updated = 0

        for researcher in researchers:
            if researcher.id and researcher.id in scores:
                researcher.pagerank_score = scores[researcher.id]
                self.db.upsert_researcher(researcher)
                updated += 1

        return updated
