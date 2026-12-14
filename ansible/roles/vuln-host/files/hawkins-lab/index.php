<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Hawkins National Laboratory | U.S. Department of Energy</title>
    <style>
        :root {
            --primary-dark: #0a0c10;
            --accent-red: #8b0000;
            --text-gray: #d1d1d1;
            --gov-blue: #1a2a3a;
        }

        body {
            font-family: 'Times New Roman', serif;
            background-color: var(--primary-dark);
            color: white;
            margin: 0;
            line-height: 1.6;
        }

        /* Navigation */
        nav {
            background: rgba(0, 0, 0, 0.9);
            border-bottom: 1px solid #333;
            padding: 1rem 5%;
            display: flex;
            justify-content: space-between;
            align-items: center;
            position: sticky;
            top: 0;
            z-index: 100;
        }

        .logo {
            font-weight: bold;
            letter-spacing: 2px;
            text-transform: uppercase;
            font-size: 1.2rem;
        }

        .nav-links a {
            color: var(--text-gray);
            text-decoration: none;
            margin-left: 20px;
            font-size: 0.9rem;
            text-transform: uppercase;
        }

        /* Hero Section */
        .hero {
            height: 80vh;
            background: linear-gradient(rgba(10, 12, 16, 0.7), rgba(10, 12, 16, 0.7)),
                        url('./lab-img.jpg'); /* Brutalist architecture placeholder */
            background-size: cover;
            background-position: center;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            text-align: center;
            border-bottom: 4px solid var(--accent-red);
        }

        .hero h1 {
            font-size: 3.5rem;
            margin-bottom: 0.5rem;
            letter-spacing: 5px;
        }

        .hero p {
            font-style: italic;
            color: var(--text-gray);
            max-width: 600px;
        }

        /* Content Sections */
        .container {
            padding: 4rem 10%;
        }

        .grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 2rem;
            margin-top: 3rem;
        }

        .card {
            background: var(--gov-blue);
            padding: 2rem;
            border-left: 3px solid var(--accent-red);
            transition: 0.3s;
        }

        .card:hover {
            background: #253a50;
        }

        .status-badge {
            background: var(--accent-red);
            padding: 5px 12px;
            font-size: 0.7rem;
            font-weight: bold;
            letter-spacing: 1px;
            border-radius: 2px;
        }

        footer {
            text-align: center;
            padding: 2rem;
            font-size: 0.8rem;
            color: #555;
            border-top: 1px solid #222;
        }
    </style>
</head>
<body>

<nav>
    <div class="logo">HAWKINS | D.O.E.</div>
    <div class="nav-links">
        <a href="intel.php">Intel Reports</a>
        <a href="upload.php">Evidence</a>
    </div>
</nav>

<header class="hero">
    <div class="status-badge">CLASSIFIED ACCESS ONLY</div>
    <h1>HAWKIS NATIONAL LAB</h1>
    <p>Exploring the frontiers of particle physics and national security under the mandate of the U.S. Department of Energy.</p>
</header>

<main class="container">
    <section>
        <h2 style="text-transform: uppercase; letter-spacing: 2px; border-bottom: 1px solid #333; padding-bottom: 10px;">Current Research Wings</h2>
        <div class="grid">
            <div class="card">
                <h3>Electromagnetic Research</h3>
                <p>Analyzing localized fluctuations in the magnetosphere and their effects on power grid stability.</p>
            </div>
            <div class="card">
                <h3>Sensory Deprivation</h3>
                <p>Studying the psychological limits of human consciousness in isolated, high-stress environments.</p>
            </div>
            <div class="card">
                <h3>Quantum Mechanics</h3>
                <p>Probing the theoretical fabric of space-time and potential multi-dimensional intersections.</p>
            </div>
        </div>
    </section>

    <?php 
        $access_time = date("H:i:s");
        $clearance = "Level 4 (Restricted)";
    ?>
    
    <section style="margin-top: 5rem; background: #000; padding: 2rem; border: 1px dashed #444;">
        <h3 style="color: var(--accent-red);">Internal Log Entry</h3>
        <p><strong>Timestamp:</strong> <?php echo $access_time; ?></p>
        <p><strong>Clearance:</strong> <?php echo $clearance; ?></p>
        <p style="font-family: monospace; color: #00ff00;">> System Status: All gates secure. Monitoring Department of Energy protocols. No unusual seismic activity detected in Sub-Level 4.</p>
    </section>
</main>

<footer>
    &copy; <?php echo date("Y"); ?> United States Department of Energy. Hawkins, Indiana. All Rights Reserved. <br>
    Unauthorized access is a federal offense.
</footer>

</body>
</html>